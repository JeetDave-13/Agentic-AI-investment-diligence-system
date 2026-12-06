import asyncio
import json
import socket
import threading
import time
from datetime import datetime, timezone

import httpx
import pytest
from fastapi.testclient import TestClient
from pptx import Presentation
from pptx.util import Inches
from sqlalchemy import event, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.agents.research_tasks import build_research_task
from app.core.config import Settings, get_settings
from app.database import connection
from app.database.models import (
    AnalysisEvent,
    Base,
    ClaimRecord,
    ResearchFindingRecord,
    ResearchSourceRecord,
    ResearchTaskRecord,
)
from app.schemas.claims import ExtractedClaim
from app.schemas.research import ResearchFindingBatch, ResearchProviderResult
from app.tools.research_provider import ResearchProvider, ResearchProviderUnavailable

COMPANY = "Northstar"
CLAIM_TEXT = "Northstar's addressable market will reach $2 billion by 2030."
CLAIM_QUOTE = CLAIM_TEXT
SOURCE_URL = "https://www.grandviewresearch.com/report/northstar-market"
SOURCE_CONTENT = (
    "The 2025 report estimates that Northstar's addressable market will reach "
    "$2 billion by 2030."
)
RETRIEVED_AT = datetime(2025, 1, 16, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def forbid_external_network(monkeypatch):
    allowed_local_listeners = set()
    listeners_lock = threading.Lock()
    original_listen = socket.socket.listen
    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex

    def endpoint(address):
        if isinstance(address, tuple) and len(address) >= 2:
            return address[0], address[1]
        return None

    def tracked_listen(sock, backlog=0):
        result = original_listen(sock, backlog)
        address = endpoint(sock.getsockname())
        if address and address[0] in {"127.0.0.1", "::1"}:
            with listeners_lock:
                allowed_local_listeners.add(address)
        return result

    def guarded_connect(original, sock, address):
        target = endpoint(address)
        with listeners_lock:
            if target in allowed_local_listeners:
                allowed_local_listeners.remove(target)
                return original(sock, address)
        raise AssertionError("A real network call is forbidden in this test.")

    def reject_network(*args, **kwargs):
        raise AssertionError("A real network or HTTP call is forbidden in this test.")

    monkeypatch.setattr(socket.socket, "listen", tracked_listen)
    monkeypatch.setattr(
        socket.socket,
        "connect",
        lambda sock, address: guarded_connect(original_connect, sock, address),
    )
    monkeypatch.setattr(
        socket.socket,
        "connect_ex",
        lambda sock, address: guarded_connect(original_connect_ex, sock, address),
    )
    monkeypatch.setattr(socket, "create_connection", reject_network)
    monkeypatch.setattr(socket, "getaddrinfo", reject_network)
    monkeypatch.setattr(httpx.AsyncClient, "send", reject_network)


@pytest.fixture
def api_client(tmp_path, monkeypatch):
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine.sync_engine, "connect")
    def enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    async def create_tables():
        async with engine.begin() as database_connection:
            await database_connection.run_sync(Base.metadata.create_all)

    asyncio.run(create_tables())
    session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(connection, "engine", engine)
    monkeypatch.setattr(connection, "AsyncSessionLocal", session_factory)
    monkeypatch.setattr(connection, "SessionLocal", session_factory)

    from app.main import app

    settings = get_settings()
    monkeypatch.setattr(settings, "upload_dir", tmp_path)

    async def override_session():
        async with session_factory() as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, connection.get_session, override_session)
    with TestClient(app) as client:
        yield client, session_factory
    asyncio.run(engine.dispose())


class FixedResearchProvider(ResearchProvider):
    configured = True

    def __init__(self, name, *, failing=False, no_results=False):
        self.name = name
        self.failing = failing
        self.no_results = no_results
        self.search_calls = []
        self.fetch_calls = []
        self.result = ResearchProviderResult(
            title="Northstar Market Outlook",
            url=SOURCE_URL,
            content=SOURCE_CONTENT,
            source_type="industry_report",
            publication_date="2025-01-15",
            retrieved_at=RETRIEVED_AT,
        )

    async def search(self, query, max_results):
        self.search_calls.append((query, max_results))
        if self.failing:
            raise ResearchProviderUnavailable(f"{self.name} is unavailable")
        if self.no_results:
            return []
        return [self.result][:max_results]

    async def fetch(self, url):
        self.fetch_calls.append(url)
        if self.failing:
            raise ResearchProviderUnavailable(f"{self.name} is unavailable")
        return self.result.model_copy(update={"url": url})


class SchemaDrivenModelRouter:
    def __init__(self, *, category="market", finding_mode="grounded"):
        self.category = category
        self.finding_mode = finding_mode
        self.calls = []

    async def complete_json(self, system, prompt, Schema):
        self.calls.append((Schema.__name__, system, prompt))
        if Schema.__name__ == "_ClaimsBatch":
            return Schema.model_validate(
                {
                    "claims": [
                        {
                            "claim_id": "model-supplied-id",
                            "claim_text": CLAIM_TEXT,
                            "category": self.category,
                            "slide_number": 99,
                            "exact_quote": CLAIM_QUOTE,
                        }
                    ]
                }
            )

        assert Schema is ResearchFindingBatch
        evidence = (
            "This invented sentence is absent from every retrieved source."
            if self.finding_mode == "invented_quote"
            else SOURCE_CONTENT
        )
        source_url = (
            "https://example.invalid/not-returned-by-a-provider"
            if self.finding_mode == "invented_url"
            else SOURCE_URL
        )
        return Schema.model_validate(
            {
                "findings": [
                    {
                        "finding_summary": "The report states the market estimate.",
                        "evidence_text": evidence,
                        "stance": "supports",
                        "stance_rationale": "The report gives the stated market estimate.",
                        "source_url": source_url,
                        "relevance": 0.9,
                    }
                ]
            }
        )


def install_pipeline_boundaries(
    monkeypatch,
    *,
    category="market",
    finding_mode="grounded",
    providers=None,
):
    from app.agents import base
    from app.services import research_runner

    provider_map = providers or {
        "fixed": FixedResearchProvider("fixed")
    }
    router = SchemaDrivenModelRouter(
        category=category,
        finding_mode=finding_mode,
    )
    settings = Settings(
        research_provider_order=list(provider_map),
        research_cache_enabled=False,
        research_max_concurrency=1,
        research_max_tasks_per_analysis=10,
        research_max_analysis_time_seconds=5,
        research_task_timeout_seconds=3,
        research_max_queries_per_task=2,
        research_max_fetches_per_task=2,
        research_max_model_calls_per_task=1,
        research_max_results_per_query=2,
        research_rate_limit_seconds=0,
    )
    monkeypatch.setattr(base, "ModelRouter", lambda: router)
    monkeypatch.setattr(
        research_runner,
        "ModelRouter",
        lambda **_kwargs: router,
    )
    monkeypatch.setattr(research_runner, "get_settings", lambda: settings)
    monkeypatch.setattr(
        research_runner,
        "build_research_providers",
        lambda _settings: provider_map,
    )
    return router, provider_map


def make_pptx_bytes():
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    textbox = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(8), Inches(2))
    textbox.text_frame.text = CLAIM_QUOTE
    from io import BytesIO

    buffer = BytesIO()
    presentation.save(buffer)
    return buffer.getvalue()


def upload_deck(client):
    response = client.post(
        "/analysis",
        files={
            "file": (
                "northstar.pptx",
                make_pptx_bytes(),
                "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            )
        },
    )
    assert response.status_code == 202, response.text
    analysis_id = response.json()["analysis_id"]

    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        analysis = client.get(f"/api/analyses/{analysis_id}")
        if analysis.status_code == 200 and analysis.json()["status"] in {
            "completed",
            "failed",
        }:
            return analysis_id, analysis.json()
    pytest.fail("Analysis did not reach a terminal status within five seconds.")


async def read_records(session_factory, analysis_id):
    async with session_factory() as session:
        claims = list(
            await session.scalars(
                select(ClaimRecord).where(ClaimRecord.analysis_id == analysis_id)
            )
        )
        tasks = list(
            await session.scalars(
                select(ResearchTaskRecord).where(
                    ResearchTaskRecord.analysis_id == analysis_id
                )
            )
        )
        sources = list(await session.scalars(select(ResearchSourceRecord)))
        findings = list(
            await session.scalars(
                select(ResearchFindingRecord).where(
                    ResearchFindingRecord.analysis_id == analysis_id
                )
            )
        )
        events = list(
            await session.scalars(
                select(AnalysisEvent)
                .where(AnalysisEvent.analysis_id == analysis_id)
                .order_by(AnalysisEvent.sequence)
            )
        )
        foreign_key_violations = list(
            (await session.execute(text("PRAGMA foreign_key_check"))).all()
        )
        return claims, tasks, sources, findings, events, foreign_key_violations


def test_upload_runs_real_research_pipeline_and_persists_grounded_evidence(
    api_client, monkeypatch
):
    client, session_factory = api_client
    router, providers = install_pipeline_boundaries(monkeypatch)
    analysis_id, analysis = upload_deck(client)

    assert analysis["status"] == "completed"
    assert analysis["claim_count"] == 1
    (
        claims,
        tasks,
        sources,
        findings,
        persisted_events,
        foreign_key_violations,
    ) = asyncio.run(
        read_records(session_factory, analysis_id)
    )
    assert len(claims) == 1
    claim = claims[0]
    assert claim.id
    assert claim.claim_id == "claim-1"
    assert claim.category == "market"
    assert claim.slide_number == 1
    assert claim.exact_quote == CLAIM_QUOTE
    assert claim.claim_text == CLAIM_TEXT

    assert len(tasks) == 1
    task = tasks[0]
    assert task.claim_id == claim.claim_id
    assert task.analysis_id == claim.analysis_id == analysis_id
    assert task.agent == "market"
    assert task.status == "evidence_found"
    assert task.finished_at is not None
    provider = providers["fixed"]
    assert provider.search_calls
    assert any(CLAIM_TEXT in query for query, _limit in provider.search_calls)
    assert provider.fetch_calls == [SOURCE_URL]
    assert [call[0] for call in router.calls] == ["_ClaimsBatch", "ResearchFindingBatch"]
    assert SOURCE_CONTENT in router.calls[1][2]

    assert len(sources) == 1
    source = sources[0]
    assert source.url == SOURCE_URL
    assert source.title == "Northstar Market Outlook"
    assert source.source_type == "industry_report"
    assert source.publication_date == "2025-01-15"
    assert source.retrieved_at.replace(tzinfo=timezone.utc) == RETRIEVED_AT
    assert source.content == provider.result.content
    assert source.credibility == "high"
    assert source.credibility_reason
    assert len(findings) == 1
    finding = findings[0]
    assert finding.claim_id == claim.claim_id
    assert finding.analysis_id == analysis_id
    assert finding.task_id == task.id
    assert finding.source_id == source.id
    assert finding.source_url == SOURCE_URL
    assert finding.evidence_text in source.content
    assert finding.finding_summary == "The report states the market estimate."
    assert {row.url for row in sources} <= {provider.result.url}
    assert {row.source_url for row in findings} <= {provider.result.url}
    assert foreign_key_violations == []

    claims_response = client.get(f"/claims/{analysis_id}")
    findings_response = client.get(f"/research/{analysis_id}/findings")
    evidence_response = client.get(
        f"/research/{analysis_id}/claims/{claim.claim_id}/evidence"
    )
    assert claims_response.status_code == 200
    assert claims_response.json()["claims"][0]["claim_id"] == claim.claim_id
    assert findings_response.status_code == 200
    assert findings_response.json()[0]["finding_id"] == finding.finding_id
    assert evidence_response.status_code == 200
    evidence = evidence_response.json()[0]
    assert evidence["claim_id"] == claim.claim_id
    assert evidence["source_title"] == "Northstar Market Outlook"
    assert evidence["source_url"] == SOURCE_URL
    assert evidence["publication_date"] == "2025-01-15"
    assert evidence["credibility"] == "high"
    assert evidence["credibility_reason"]
    assert evidence["evidence_text"] == SOURCE_CONTENT

    # The frontend adapter maps this API payload to its Evidence field names.
    frontend_stance = (
        "supporting"
        if evidence["stance"] == "supports"
        else "contradicting"
        if evidence["stance"] == "contradicts"
        else "neutral"
    )
    frontend_evidence = {
        "id": evidence["finding_id"],
        "claim_id": evidence["claim_id"],
        "stance": frontend_stance,
        "source_name": evidence["source_title"],
        "source_url": evidence["source_url"],
        "published_date": evidence["publication_date"],
        "credibility": evidence["credibility"],
        "credibility_note": evidence["credibility_reason"],
        "excerpt": evidence["evidence_text"],
    }
    assert set(frontend_evidence) == {
        "id",
        "claim_id",
        "stance",
        "source_name",
        "source_url",
        "published_date",
        "credibility",
        "credibility_note",
        "excerpt",
    }
    assert frontend_evidence["stance"] == "supporting"

    assert [event.event for event in persisted_events][-1] == "done"
    sse = client.get(f"/events/{analysis_id}")
    assert sse.status_code == 200
    sse_events = [
        json.loads(block.split("data: ", 1)[1])
        for block in sse.text.strip().split("\n\n")
        if "data: " in block
    ]
    research_events = [
        event for event in sse_events if event["event"] == "research_agents"
    ]
    assert [event["status"] for event in research_events] == [
        "running",
        "running",
        "completed",
    ]
    assert sse_events[-1]["event"] == "done"
    assert [event["sequence"] for event in sse_events] == sorted(
        event["sequence"] for event in sse_events
    )
    assert sse.text.rstrip().endswith("}")
    assert persisted_events[-1].event == "done"


@pytest.mark.parametrize(
    ("finding_mode", "expected_discarded"),
    [("invented_quote", 1), ("invented_url", 1)],
)
def test_ungrounded_findings_are_discarded_without_persistence(
    api_client, monkeypatch, finding_mode, expected_discarded
):
    client, session_factory = api_client
    router, providers = install_pipeline_boundaries(
        monkeypatch,
        finding_mode=finding_mode,
    )
    analysis_id, analysis = upload_deck(client)
    claims, tasks, sources, findings, _events, _fk = asyncio.run(
        read_records(session_factory, analysis_id)
    )
    assert analysis["status"] == "completed"
    assert len(claims) == 1
    assert tasks[0].status == "no_relevant_evidence"
    assert tasks[0].discarded_findings == expected_discarded
    assert findings == []
    assert sources == []
    assert providers["fixed"].search_calls
    assert router.calls[-1][0] == "ResearchFindingBatch"


def test_empty_provider_results_are_not_replaced_with_invented_findings(
    api_client, monkeypatch
):
    client, session_factory = api_client
    router, providers = install_pipeline_boundaries(
        monkeypatch,
        providers={"empty": FixedResearchProvider("empty", no_results=True)},
    )
    analysis_id, analysis = upload_deck(client)
    claims, tasks, sources, findings, _events, _fk = asyncio.run(
        read_records(session_factory, analysis_id)
    )
    assert analysis["status"] == "completed"
    assert len(claims) == 1
    assert tasks[0].status == "no_relevant_evidence"
    assert findings == []
    assert sources == []
    assert providers["empty"].search_calls
    assert len(router.calls) == 1
    assert router.calls[0][0] == "_ClaimsBatch"


def test_provider_failure_falls_back_and_records_the_failure(
    api_client, monkeypatch, caplog
):
    client, session_factory = api_client
    first = FixedResearchProvider("first", failing=True)
    second = FixedResearchProvider("second")
    router, providers = install_pipeline_boundaries(
        monkeypatch,
        providers={"first": first, "second": second},
    )
    with caplog.at_level("WARNING", logger="app.tools.providers"):
        analysis_id, analysis = upload_deck(client)
    claims, tasks, sources, findings, _events, _fk = asyncio.run(
        read_records(session_factory, analysis_id)
    )
    assert analysis["status"] == "completed"
    assert len(claims) == 1
    assert tasks[0].status == "evidence_found"
    assert first.search_calls and second.search_calls
    assert "first is unavailable" in caplog.text
    assert len(sources) == len(findings) == 1
    assert findings[0].source_url == second.result.url
    assert router.calls[-1][0] == "ResearchFindingBatch"
    assert providers["second"] is second


def test_all_provider_failures_keep_claim_and_finish_analysis(api_client, monkeypatch):
    client, session_factory = api_client
    router, providers = install_pipeline_boundaries(
        monkeypatch,
        providers={
            "first": FixedResearchProvider("first", failing=True),
            "second": FixedResearchProvider("second", failing=True),
        },
    )
    analysis_id, analysis = upload_deck(client)
    claims, tasks, sources, findings, _events, _fk = asyncio.run(
        read_records(session_factory, analysis_id)
    )
    assert analysis["status"] == "completed"
    assert len(claims) == 1
    assert tasks[0].status == "provider_unavailable"
    assert tasks[0].error_message
    assert sources == []
    assert findings == []
    assert all(provider.search_calls for provider in providers.values())
    assert router.calls[0][0] == "_ClaimsBatch"
    stream = client.get(f"/events/{analysis_id}").text
    assert stream.rstrip().endswith("}")
    assert "event: done" in stream


def test_unsupported_category_is_persisted_as_not_researchable(
    api_client, monkeypatch
):
    client, session_factory = api_client
    router, providers = install_pipeline_boundaries(monkeypatch, category="other")
    analysis_id, analysis = upload_deck(client)
    claims, tasks, sources, findings, _events, _fk = asyncio.run(
        read_records(session_factory, analysis_id)
    )
    assert analysis["status"] == "completed"
    assert len(claims) == 1
    assert claims[0].category == "other"
    assert tasks[0].status == "not_researchable"
    assert tasks[0].agent == "not_researchable"
    assert "other" in tasks[0].error_message
    assert providers["fixed"].search_calls == []
    assert sources == []
    assert findings == []
    assert router.calls[0][0] == "_ClaimsBatch"


@pytest.mark.parametrize(
    ("category", "expected_agent"),
    [
        ("market", "market"),
        ("financial", "financial"),
        ("traction", "traction"),
        ("technology", "product"),
        ("competition", "competition"),
        ("team", "team"),
        ("business_model", "financial"),
    ],
)
def test_every_supported_claim_category_routes_to_its_specialist(
    category, expected_agent
):
    task = build_research_task(
        "analysis-routing",
        COMPANY,
        ExtractedClaim(
            claim_id="claim-1",
            claim_text=f"Northstar has a researchable {category} assertion.",
            category=category,
            slide_number=1,
            exact_quote=f"Northstar has a researchable {category} assertion.",
        ),
    )
    assert task.agent == expected_agent
