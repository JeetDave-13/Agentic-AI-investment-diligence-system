import os
import asyncio
import json
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

os.environ["DATABASE_URL"] = "sqlite:///:memory:"

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402
from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
import pymupdf  # noqa: E402
from pptx import Presentation  # noqa: E402
from pptx.util import Inches  # noqa: E402

from app.database import connection  # noqa: E402
from app.database.models import (  # noqa: E402
    Base,
    AnalysisRun,
    ClaimRecord,
    ResearchFindingRecord,
    ResearchSourceRecord,
    ResearchTaskRecord,
)
from app.graph.events import ProgressEvent  # noqa: E402
from app.schemas.claims import ClaimsExtractionResult, ExtractedClaim  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.services.model_providers.base import (  # noqa: E402
    BaseModelProvider,
    ProviderResponse,
)
from app.services.model_router import ModelRouter  # noqa: E402


async def _create_tables(engine):
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)


def _client(tmp_path, monkeypatch):
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    asyncio.run(
        _create_tables(engine)
    )
    SessionLocal = async_sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(connection, "engine", engine)
    monkeypatch.setattr(connection, "AsyncSessionLocal", SessionLocal)
    monkeypatch.setattr(connection, "SessionLocal", SessionLocal)

    from app.core.config import get_settings
    from app.main import app

    monkeypatch.setattr(get_settings(), "upload_dir", tmp_path)
    async def override_session():
        async with SessionLocal() as session:
            yield session

    app.dependency_overrides[connection.get_session] = override_session
    return TestClient(app)


def test_health(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch) as client:
        assert client.get("/api/health").json()["status"] == "ok"


def test_list_is_empty_for_new_user(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch) as client:
        assert client.get("/api/analyses").json() == []


def test_upload_rejects_wrong_type(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch) as client:
        res = client.post(
            "/api/analyses",
            data={"company_name": "Acme"},
            files={"file": ("deck.txt", b"hello", "text/plain")},
        )
        assert res.status_code == 422


def test_upload_rejects_spoofed_pdf(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch) as client:
        res = client.post(
            "/api/analyses",
            data={"company_name": "Acme"},
            files={"file": ("deck.pdf", b"not a pdf", "application/pdf")},
        )
        assert res.status_code == 422


def test_upload_accepts_pdf_and_lists_it(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch) as client:
        res = client.post(
            "/api/analyses",
            data={"company_name": "Acme", "context": "Seed round"},
            files={"file": ("deck.pdf", b"%PDF-1.4 test", "application/pdf")},
        )
        assert res.status_code == 201
        body = res.json()
        assert body["status"] == "queued" and body["claim_count"] is None
        assert len(client.get("/api/analyses").json()) == 1
        assert client.get(f"/api/analyses/{body['id']}").status_code == 200


def test_history_upload_starts_claim_analysis(tmp_path, monkeypatch):
    _install_mock_analysis(monkeypatch)
    with _client(tmp_path, monkeypatch) as client:
        response = client.post(
            "/api/analyses",
            data={"company_name": "Northstar"},
            files={"file": ("northstar.pdf", _pdf_bytes(), "application/pdf")},
        )
        assert response.status_code == 201
        analysis_id = response.json()["id"]
        claims = client.get(f"/claims/{analysis_id}").json()
        assert claims["status"] == "completed"
        assert claims["claims"][0]["exact_quote"] == "Northstar serves 120 clinics."


def test_pipeline_api_uses_test_fake_provider(tmp_path, monkeypatch):
    from app.graph import nodes
    from app.agents.claims_analyst import ClaimsAnalystAgent

    router = ModelRouter(
        settings=Settings(
            llm_provider="fake",
            llm_fallback_providers=[],
            model_cache_enabled=False,
        ),
        providers={"fake": FakePipelineProvider()},
    )
    monkeypatch.setattr(
        nodes,
        "ClaimsAnalystAgent",
        lambda: ClaimsAnalystAgent(model_router=router),
    )
    with _client(tmp_path, monkeypatch) as client:
        uploaded = client.post(
            "/analysis",
            files={"file": ("sample.pdf", _pdf_bytes(), "application/pdf")},
        )
        analysis_id = uploaded.json()["analysis_id"]
        claims = client.get(f"/claims/{analysis_id}").json()
        assert claims["status"] == "completed"
        assert claims["claims"][0]["exact_quote"] == "A valid sample pitch deck."
        events = client.get(f"/events/{analysis_id}").text
        assert "event: research_agents" in events
        assert "event: done" in events
        research = client.get(f"/research/{analysis_id}").json()
        assert research["status"] == "partial"
        assert research["counts"]["not_researchable"] == 1


def test_end_to_end_pipeline_persists_research_evidence_and_done(tmp_path, monkeypatch):
    from app.graph import nodes
    from app.graph import workflow
    from app.agents.claims_analyst import ClaimsAnalystAgent
    from app.services.research_runner import ResearchCoordinator
    from app.services import verification_runner
    from app.tools.research_provider import ResearchProvider
    from app.schemas.research import (
        ResearchProviderResult,
        ResearchFindingBatch,
    )
    from app.schemas.verification import FindingInterpretation

    class PipelineResearchProvider(ResearchProvider):
        name = "pipeline_mock"
        configured = True

        async def search(self, query, max_results):
            del query
            return [
                ResearchProviderResult(
                    title="Northstar customer report",
                    url="https://northstar.example/report",
                    content="Northstar serves 120 clinics.",
                    source_type="company_website",
                    publication_date="2025-01-01",
                    retrieved_at="2025-01-02T00:00:00Z",
                )
            ][:max_results]

        async def fetch(self, url):
            return ResearchProviderResult(
                title="Northstar customer report",
                url=url,
                content="Northstar serves 120 clinics.",
                source_type="company_website",
                publication_date="2025-01-01",
                retrieved_at="2025-01-02T00:00:00Z",
            )

    class PipelineModelRouter:
        async def complete_json(self, system, prompt, Schema):
            del system
            if Schema is ResearchFindingBatch:
                return ResearchFindingBatch(
                    findings=[
                        {
                            "finding_summary": "The report confirms 120 clinics.",
                            "evidence_text": "Northstar serves 120 clinics.",
                            "stance": "supports",
                            "stance_rationale": "The clinic count is stated directly.",
                            "source_url": "https://northstar.example/report",
                            "relevance": 0.95,
                        }
                    ]
                )
            assert Schema is FindingInterpretation
            import re

            finding_id = re.search(r"'finding_id': '([^']+)'", prompt).group(1)
            return FindingInterpretation(
                finding_id=finding_id,
                directness=1,
                entity_matches=True,
                period_matches=True,
                rationale="The stored evidence directly addresses the claim.",
            )

    async def mock_extract_claims(state):
        from app.graph.events import create_progress_event
        claim = ExtractedClaim(
            claim_id="northstar-traction",
            claim_text="Northstar serves 120 clinics.",
            category="traction",
            slide_number=1,
            exact_quote="Northstar serves 120 clinics.",
        )
        claims = ClaimsExtractionResult(
            document_name="northstar.pdf",
            total_claims=1,
            claims=[claim],
        )
        event = create_progress_event(
            analysis_id=state["analysis_id"],
            event="claims_extraction_completed",
            status="completed",
            message="Extracted 1 claims.",
            sequence=len(state.get("progress_events", [])) + 1,
        )
        return {
            "claims": claims,
            "current_step": "extract_claims",
            "status": "running",
            "progress_events": [*state.get("progress_events", []), event],
        }

    monkeypatch.setattr(nodes, "extract_claims", mock_extract_claims)
    monkeypatch.setattr(workflow, "extract_claims", mock_extract_claims)

    with _client(tmp_path, monkeypatch) as client:
        provider = PipelineResearchProvider()
        research_router = PipelineModelRouter()
        monkeypatch.setattr(
            verification_runner,
            "ModelRouter",
            lambda **_kwargs: research_router,
        )
        settings = Settings(
            research_provider_order=["pipeline_mock"],
            research_cache_enabled=False,
            research_max_concurrency=1,
            research_max_tasks_per_analysis=10,
            research_max_analysis_time_seconds=10,
            research_task_timeout_seconds=5,
            research_max_queries_per_task=2,
            research_max_fetches_per_task=2,
            research_max_model_calls_per_task=1,
            research_max_results_per_query=2,
        )

        def coordinator_factory():
            from app.database import connection
            return ResearchCoordinator(
                settings=settings,
                providers={"pipeline_mock": provider},
                model_router=research_router,
                session_factory=connection.AsyncSessionLocal,
            )

        monkeypatch.setattr(nodes, "_create_research_coordinator", coordinator_factory)
        upload = client.post(
            "/analysis",
            files={"file": ("northstar.pdf", _pdf_bytes(), "application/pdf")},
        )
        analysis_id = upload.json()["analysis_id"]

        import time
        for _ in range(100):
            claims_response = client.get(f"/claims/{analysis_id}")
            tasks_response = client.get(f"/research/{analysis_id}/tasks")
            if claims_response.status_code == 200 and claims_response.json()["status"] == "completed":
                if tasks_response.status_code == 200 and tasks_response.json():
                    break
            if tasks_response.status_code == 200 and tasks_response.json():
                break
            time.sleep(0.05)

        async def read_records():
            async with connection.AsyncSessionLocal() as session:
                tasks = list(await session.scalars(
                    select(ResearchTaskRecord).where(
                        ResearchTaskRecord.analysis_id == analysis_id
                    )
                ))
                sources = list(await session.scalars(
                    select(ResearchSourceRecord).where(
                        ResearchSourceRecord.normalized_url
                        == "https://northstar.example/report"
                    )
                ))
                findings = list(await session.scalars(
                    select(ResearchFindingRecord).where(
                        ResearchFindingRecord.analysis_id == analysis_id
                    )
                ))
                return tasks, sources, findings

        tasks, sources, findings = asyncio.run(read_records())
        assert len(tasks) == 1
        assert tasks[0].claim_id == "northstar-traction"
        assert tasks[0].status == "evidence_found"
        assert len(sources) == 1
        assert len(findings) == 1
        assert findings[0].claim_id == "northstar-traction"

        evidence = client.get(
            f"/research/{analysis_id}/claims/northstar-traction/evidence"
        )
        finding_results = client.get(f"/research/{analysis_id}/findings")
        assert evidence.status_code == 200
        assert evidence.json()[0]["source_url"] == "https://northstar.example/report"
        assert finding_results.status_code == 200
        assert finding_results.json()[0]["claim_id"] == "northstar-traction"
        assert "event: done" in client.get(f"/events/{analysis_id}").text


def _pdf_bytes():
    document = pymupdf.open()
    document.new_page().insert_text((72, 72), "A valid sample pitch deck.")
    buffer = BytesIO(document.tobytes())
    document.close()
    return buffer.getvalue()


class FakePipelineProvider(BaseModelProvider):
    name = "fake"

    @property
    def model(self):
        return "fake-model"

    async def generate(
        self,
        prompt,
        system_prompt=None,
        temperature=0.0,
        response_format=None,
    ):
        del prompt, system_prompt, temperature, response_format
        return ProviderResponse(
            text=json.dumps(
                {
                    "claims": [
                        {
                            "claim_id": "fake-claim",
                            "claim_text": "The sample deck is valid.",
                            "category": "other",
                            "slide_number": 1,
                            "exact_quote": "A valid sample pitch deck.",
                            "context": None,
                        }
                    ]
                }
            ),
            provider=self.name,
            model=self.model,
        )


def _pptx_bytes():
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    slide.shapes.add_textbox(Inches(1), Inches(1), Inches(5), Inches(1)).text = (
        "A valid sample pitch deck."
    )
    buffer = BytesIO()
    presentation.save(buffer)
    return buffer.getvalue()


def _mock_result(document_name="northstar.pdf"):
    return ClaimsExtractionResult(
        document_name=document_name,
        total_claims=1,
        claims=[
            ExtractedClaim(
                claim_id="claim-1",
                claim_text="Northstar serves 120 clinics.",
                category="traction",
                slide_number=1,
                exact_quote="Northstar serves 120 clinics.",
            )
        ],
    )


def _mock_events(analysis_id, final_event="done"):
    event_names = [
        "analysis_started",
        "parsing_started",
        "parsing_completed",
        "claims_extraction_started",
    ]
    if final_event == "done":
        event_names.extend(["claims_extraction_completed", "done"])
    else:
        event_names.append("analysis_failed")
    for sequence, event_name in enumerate(event_names, start=1):
        terminal = event_name in {"done", "analysis_failed"}
        if event_name == "analysis_failed":
            event_status = "failed"
        elif event_name in {
            "parsing_completed",
            "claims_extraction_completed",
            "done",
        }:
            event_status = "completed"
        else:
            event_status = "running"
        yield ProgressEvent(
            analysis_id=analysis_id,
            event=event_name,
            status=event_status,
            message="Analysis finished." if terminal else "Working.",
            sequence=sequence,
            timestamp="2026-01-01T00:00:00Z",
        )


def _install_mock_analysis(monkeypatch, *, failed=False):
    from app.services import analysis_runner

    async def mock_run_analysis(
        analysis_id,
        document_path,
        event_callback,
        claims_ready_callback=None,
    ):
        claims = None if failed else _mock_result(Path(document_path).name)
        if claims is not None and claims_ready_callback is not None:
            await claims_ready_callback(claims)
        final_event = "analysis_failed" if failed else "done"
        for event in _mock_events(analysis_id, final_event):
            await event_callback(event)
        return {
            "status": "failed" if failed else "completed",
            "claims": claims,
        }

    monkeypatch.setattr(analysis_runner, "run_analysis", mock_run_analysis)


def test_post_analysis_uploads_pdf_and_persists_claims(tmp_path, monkeypatch):
    _install_mock_analysis(monkeypatch)
    with _client(tmp_path, monkeypatch) as client:
        response = client.post(
            "/analysis",
            files={"file": ("northstar.pdf", _pdf_bytes(), "application/pdf")},
        )
        assert response.status_code == 202
        analysis_id = response.json()["analysis_id"]
        assert response.json()["status"] == "queued"

        claims_response = client.get(f"/claims/{analysis_id}")
        assert claims_response.status_code == 200
        body = claims_response.json()
        assert body["status"] == "completed"
        assert body["total_claims"] == 1
        assert body["claims"][0]["claim_text"] == "Northstar serves 120 clinics."


def test_post_analysis_uploads_pptx(tmp_path, monkeypatch):
    _install_mock_analysis(monkeypatch)
    with _client(tmp_path, monkeypatch) as client:
        response = client.post(
            "/analysis",
            files={"file": ("northstar.pptx", _pptx_bytes(), "application/vnd.openxmlformats-officedocument.presentationml.presentation")},
        )
        assert response.status_code == 202
        claims_response = client.get(
            f"/claims/{response.json()['analysis_id']}"
        )
        assert claims_response.json()["status"] == "completed"


def test_upload_filename_cannot_escape_upload_directory(tmp_path, monkeypatch):
    _install_mock_analysis(monkeypatch)
    with _client(tmp_path, monkeypatch) as client:
        response = client.post(
            "/analysis",
            files={"file": ("..\\..\\outside.pdf", _pdf_bytes(), "application/pdf")},
        )
        assert response.status_code == 202
        assert len(list(tmp_path.glob("*.pdf"))) == 1
        assert not (tmp_path.parent / "outside.pdf").exists()


def test_post_analysis_rejects_unsupported_and_invalid_files(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch) as client:
        unsupported = client.post(
            "/analysis",
            files={"file": ("deck.txt", b"no", "text/plain")},
        )
        invalid_pdf = client.post(
            "/analysis",
            files={"file": ("deck.pdf", b"not pdf", "application/pdf")},
        )
        assert unsupported.status_code == 415
        assert invalid_pdf.status_code == 400


def test_post_analysis_requires_a_file(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch) as client:
        response = client.post("/analysis")
        assert response.status_code == 400


def test_post_analysis_hides_unexpected_storage_errors(tmp_path, monkeypatch):
    from app.core.config import get_settings

    blocked_path = tmp_path / "not-a-directory"
    blocked_path.write_text("block uploads", encoding="utf-8")

    with _client(tmp_path, monkeypatch) as client:
        monkeypatch.setattr(get_settings(), "upload_dir", blocked_path)
        response = client.post(
            "/analysis",
            files={"file": ("northstar.pdf", _pdf_bytes(), "application/pdf")},
        )
        assert response.status_code == 500
        assert response.json() == {"detail": "Could not save the uploaded document."}


def test_post_analysis_enforces_upload_limit(tmp_path, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "max_upload_mb", 0)
    with _client(tmp_path, monkeypatch) as client:
        response = client.post(
            "/analysis",
            files={"file": ("deck.pdf", _pdf_bytes(), "application/pdf")},
        )
        assert response.status_code == 413


def test_claims_endpoint_returns_404_for_unknown_analysis(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch) as client:
        response = client.get("/claims/does-not-exist")
        assert response.status_code == 404


def test_sse_delivers_ordered_graph_events(tmp_path, monkeypatch):
    _install_mock_analysis(monkeypatch)
    with _client(tmp_path, monkeypatch) as client:
        response = client.post(
            "/analysis",
            files={"file": ("northstar.pdf", _pdf_bytes(), "application/pdf")},
        )
        analysis_id = response.json()["analysis_id"]
        events_response = client.get(f"/events/{analysis_id}")

        assert events_response.status_code == 200
        assert events_response.headers["content-type"].startswith("text/event-stream")
        body = events_response.text
        assert "id: 1\nevent: analysis_started\ndata: " in body
        assert body.index("event: parsing_started") < body.index(
            "event: parsing_completed"
        )
        assert "event: done" in body


def test_sse_replays_from_last_event_id(tmp_path, monkeypatch):
    _install_mock_analysis(monkeypatch)
    with _client(tmp_path, monkeypatch) as client:
        response = client.post(
            "/analysis",
            files={"file": ("northstar.pdf", _pdf_bytes(), "application/pdf")},
        )
        analysis_id = response.json()["analysis_id"]
        replay = client.get(
            f"/events/{analysis_id}",
            headers={"Last-Event-ID": "3"},
        )

        assert replay.status_code == 200
        assert "event: parsing_started" not in replay.text
        assert "id: 4\nevent: claims_extraction_started" in replay.text
        assert "id: 5\nevent: claims_extraction_completed" in replay.text
        assert "event: done" in replay.text


def test_sse_rejects_invalid_last_event_id(tmp_path, monkeypatch):
    _install_mock_analysis(monkeypatch)
    with _client(tmp_path, monkeypatch) as client:
        response = client.post(
            "/analysis",
            files={"file": ("northstar.pdf", _pdf_bytes(), "application/pdf")},
        )
        analysis_id = response.json()["analysis_id"]
        replay = client.get(
            f"/events/{analysis_id}",
            headers={"Last-Event-ID": "not-a-number"},
        )
        assert replay.status_code == 400


def test_sse_returns_404_for_unknown_analysis(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch) as client:
        assert client.get("/events/unknown").status_code == 404


def test_sse_stops_when_client_disconnects(monkeypatch):
    del monkeypatch
    from app.api.events import event_broker, stream_analysis_events

    class DisconnectedRequest:
        async def is_disconnected(self):
            return True

    class Session:
        async def get(self, model, analysis_id):
            del model
            return SimpleNamespace(id=analysis_id, status="running")

        async def scalars(self, _statement):
            del _statement
            return []

    analysis_id = "disconnect-test"
    response = asyncio.run(
        stream_analysis_events(
            analysis_id,
            DisconnectedRequest(),
            Session(),
        )
    )

    async def consume():
        return [chunk async for chunk in response.body_iterator]

    assert asyncio.run(consume()) == []
    assert not event_broker._channels[analysis_id].subscribers


def test_failed_graph_execution_persists_failure_status(tmp_path, monkeypatch):
    _install_mock_analysis(monkeypatch, failed=True)
    with _client(tmp_path, monkeypatch) as client:
        response = client.post(
            "/analysis",
            files={"file": ("northstar.pdf", _pdf_bytes(), "application/pdf")},
        )
        analysis_id = response.json()["analysis_id"]

        claims_response = client.get(f"/claims/{analysis_id}")
        assert claims_response.status_code == 200
        assert claims_response.json()["status"] == "failed"
        assert claims_response.json()["total_claims"] == 0
        assert "event: analysis_failed" in client.get(
            f"/events/{analysis_id}"
        ).text


def test_rerun_requeues_a_failed_analysis_and_replaces_event_history(
    tmp_path,
    monkeypatch,
):
    _install_mock_analysis(monkeypatch, failed=True)
    with _client(tmp_path, monkeypatch) as client:
        upload = client.post(
            "/analysis",
            files={"file": ("northstar.pdf", _pdf_bytes(), "application/pdf")},
        )
        analysis_id = upload.json()["analysis_id"]
        assert client.get(f"/claims/{analysis_id}").json()["status"] == "failed"

        _install_mock_analysis(monkeypatch)
        rerun = client.post(f"/api/analyses/{analysis_id}/rerun")
        assert rerun.status_code == 202
        assert rerun.json() == {"analysis_id": analysis_id, "status": "queued"}

        claims = client.get(f"/claims/{analysis_id}").json()
        assert claims["status"] == "completed"
        assert claims["total_claims"] == 1
        events = client.get(f"/events/{analysis_id}").text
        assert "id: 1\nevent: analysis_started" in events
        assert "event: analysis_failed" not in events
        assert "event: done" in events


def test_rerun_rejects_non_failed_analyses(tmp_path, monkeypatch):
    _install_mock_analysis(monkeypatch)
    with _client(tmp_path, monkeypatch) as client:
        upload = client.post(
            "/api/analyses",
            data={"company_name": "Northstar"},
            files={"file": ("northstar.pdf", _pdf_bytes(), "application/pdf")},
        )
        response = client.post(
            f"/api/analyses/{upload.json()['id']}/rerun"
        )
        assert response.status_code == 409


def test_research_rerun_requires_claims(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch) as client:
        async def create_empty_analysis():
            async with connection.AsyncSessionLocal.begin() as session:
                session.add(
                    AnalysisRun(
                        id="empty-research",
                        company_name="Empty",
                        filename="empty.pdf",
                        stored_path="empty.pdf",
                        status="completed",
                    )
                )
        asyncio.run(create_empty_analysis())
        response = client.post("/api/analyses/empty-research/research")
        assert response.status_code == 422


def test_research_rerun_replaces_tasks_and_findings(tmp_path, monkeypatch):
    from app.api import analyses as analyses_api

    async def mock_research_rerun(analysis_id):
        del analysis_id

    with _client(tmp_path, monkeypatch) as client:
        async def seed_analysis():
            async with connection.AsyncSessionLocal.begin() as session:
                analysis = AnalysisRun(
                    id="research-rerun",
                    company_name="Northstar",
                    filename="northstar.pdf",
                    stored_path="northstar.pdf",
                    status="completed",
                )
                claim = ClaimRecord(
                    analysis_id=analysis.id,
                    claim_id="claim-1",
                    claim_text="Northstar serves 120 clinics.",
                    category="traction",
                    slide_number=1,
                    exact_quote="Northstar serves 120 clinics.",
                )
                task = ResearchTaskRecord(
                    id="old-task",
                    analysis_id=analysis.id,
                    claim_id="claim-1",
                    agent="traction",
                    status="evidence_found",
                    entity="Northstar",
                    claim_type="factual",
                    dedupe_key="old-dedupe",
                )
                session.add_all([analysis, claim, task])
                await session.flush()
                source = ResearchSourceRecord(
                    id="old-source",
                    normalized_url="https://example.com/old",
                    url="https://example.com/old",
                    title="Old source",
                    source_type="news",
                    retrieved_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
                    content_hash="old",
                    credibility="medium",
                    credibility_reason="Old evidence.",
                    content="Old evidence.",
                )
                session.add(source)
                await session.flush()
                session.add(
                    ResearchFindingRecord(
                        finding_id="old-finding",
                        analysis_id=analysis.id,
                        claim_id="claim-1",
                        task_id="old-task",
                        source_id="old-source",
                        agent_name="traction",
                        finding_summary="Old finding",
                        evidence_text="Old evidence.",
                        stance="neutral",
                        stance_rationale="Old",
                        source_title="Old source",
                        source_url="https://example.com/old",
                        source_type="news",
                        retrieved_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
                        relevance=0.8,
                        credibility="medium",
                        credibility_reason="Old evidence.",
                        research_status="evidence_found",
                    )
                )

        asyncio.run(seed_analysis())
        monkeypatch.setattr(
            analyses_api,
            "execute_research_rerun",
            mock_research_rerun,
        )
        response = client.post("/api/analyses/research-rerun/research")
        assert response.status_code == 202

        async def count_records():
            async with connection.AsyncSessionLocal() as session:
                task_count = await session.scalar(
                    select(func.count()).select_from(ResearchTaskRecord)
                )
                finding_count = await session.scalar(
                    select(func.count()).select_from(ResearchFindingRecord)
                )
                return task_count, finding_count

        assert asyncio.run(count_records()) == (0, 0)
        assert client.post("/api/analyses/research-rerun/research").status_code == 409


def test_research_task_finding_and_evidence_endpoints(tmp_path, monkeypatch):
    _install_mock_analysis(monkeypatch)
    with _client(tmp_path, monkeypatch) as client:
        upload = client.post(
            "/analysis",
            files={"file": ("northstar.pdf", _pdf_bytes(), "application/pdf")},
        )
        analysis_id = upload.json()["analysis_id"]

        async def seed_research_records():
            async with connection.AsyncSessionLocal.begin() as session:
                task = ResearchTaskRecord(
                    id="task-1",
                    analysis_id=analysis_id,
                    claim_id="claim-1",
                    agent="traction",
                    status="evidence_found",
                    entity="Northstar",
                    metric="customers",
                    value="120",
                    time_period=None,
                    claim_type="factual",
                    dedupe_key="dedupe-1",
                    query_count=1,
                    fetch_count=1,
                    model_call_count=1,
                    discarded_findings=0,
                )
                source = ResearchSourceRecord(
                    id="source-1",
                    normalized_url="https://example.com/report",
                    url="https://example.com/report",
                    title="Customer report",
                    source_type="news",
                    publication_date="2025-01-01",
                    retrieved_at=datetime(2025, 1, 2, tzinfo=timezone.utc),
                    content_hash="content-hash",
                    credibility="medium",
                    credibility_reason="Secondary news reporting.",
                    content="Northstar serves 120 clinics.",
                )
                session.add_all([task, source])
                await session.flush()
                session.add(
                    ResearchFindingRecord(
                        finding_id="finding-1",
                        analysis_id=analysis_id,
                        claim_id="claim-1",
                        task_id="task-1",
                        source_id="source-1",
                        agent_name="traction",
                        finding_summary="A report states Northstar serves 120 clinics.",
                        evidence_text="Northstar serves 120 clinics.",
                        stance="neutral",
                        stance_rationale="The report is secondary evidence.",
                        source_title="Customer report",
                        source_url="https://example.com/report",
                        source_type="news",
                        publication_date="2025-01-01",
                        retrieved_at=datetime(2025, 1, 2, tzinfo=timezone.utc),
                        relevance=0.8,
                        credibility="medium",
                        credibility_reason="Secondary news reporting.",
                        research_status="evidence_found",
                        limitations=None,
                    )
                )

        asyncio.run(seed_research_records())
        summary = client.get(f"/research/{analysis_id}")
        tasks = client.get(f"/research/{analysis_id}/tasks")
        findings = client.get(f"/research/{analysis_id}/findings")
        evidence = client.get(
            f"/research/{analysis_id}/claims/claim-1/evidence"
        )
        detail = client.get(f"/research/{analysis_id}/findings/finding-1")

        assert summary.status_code == 200
        assert summary.json()["status"] == "completed"
        assert summary.json()["counts"]["evidence_found"] == 1
        assert tasks.json()[0]["agent"] == "traction"
        assert findings.json()[0]["stance"] == "neutral"
        assert evidence.json()[0]["evidence_text"] == "Northstar serves 120 clinics."
        assert detail.json()["finding_id"] == "finding-1"


def test_research_endpoints_return_404_for_unknown_analysis(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch) as client:
        assert client.get("/research/missing").status_code == 404
        assert client.get("/research/missing/tasks").status_code == 404
        assert client.get("/research/missing/findings").status_code == 404
