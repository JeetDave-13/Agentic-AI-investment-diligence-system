import asyncio
import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.agents.research_tasks import build_research_task, normalize_research_category
from app.core.config import Settings
from app.database.models import (
    AnalysisRun,
    Base,
    ClaimRecord,
    ResearchFindingRecord,
    ResearchTaskRecord,
)
from app.schemas.claims import ClaimsExtractionResult, ExtractedClaim
from app.schemas.research import (
    ResearchFindingBatch,
    ResearchProviderResult,
)
from app.services.research_runner import ResearchCoordinator
from app.tools.research_provider import ResearchProvider


class MockResearchProvider(ResearchProvider):
    name = "mock_research"
    configured = True

    def __init__(self):
        self.search_calls = 0
        self.fetch_calls = 0

    async def search(self, query: str, max_results: int) -> list[ResearchProviderResult]:
        del query
        self.search_calls += 1
        return [
            ResearchProviderResult(
                title="Acme customer report",
                url="https://acme.example/reports/traction",
                content="Acme serves 100 clinics.",
                source_type="other",
                publication_date="2025-01-01",
                retrieved_at="2025-01-02T00:00:00Z",
            )
        ][:max_results]

    async def fetch(self, url: str) -> ResearchProviderResult:
        self.fetch_calls += 1
        return ResearchProviderResult(
            title="Acme customer report",
            url=url,
            content="Acme serves 100 clinics. The report was published in 2025.",
            source_type="other",
            publication_date="2025-01-01",
            retrieved_at="2025-01-02T00:00:00Z",
        )


class MockResearchModelRouter:
    def __init__(self, *, invented=False):
        self.invented = invented
        self.calls = []

    async def complete_json(self, system, prompt, Schema):
        self.calls.append((system, prompt, Schema))
        evidence = (
            "The moon has 5 clinics."
            if self.invented
            else "Acme serves 100 clinics."
        )
        return ResearchFindingBatch(
            findings=[
                {
                    "finding_summary": "The source reports Acme serves 100 clinics.",
                    "evidence_text": evidence,
                    "stance": "supports",
                    "stance_rationale": "The reported clinic count matches the claim.",
                    "source_url": "https://acme.example/reports/traction",
                    "relevance": 0.9,
                }
            ]
        )


def _claim(category="traction", claim_text="Acme serves 100 clinics in 2025."):
    return ExtractedClaim(
        claim_id="claim-1",
        claim_text=claim_text,
        category=category,
        slide_number=2,
        exact_quote=claim_text,
    )


async def _create_session_factory(claim):
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)
    analysis_id = str(uuid.uuid4())
    async with session_factory.begin() as session:
        session.add(
            AnalysisRun(
                id=analysis_id,
                company_name="Acme",
                filename="acme.pdf",
                stored_path="acme.pdf",
                status="running",
            )
        )
        session.add(
            ClaimRecord(
                analysis_id=analysis_id,
                claim_id=claim.claim_id,
                claim_text=claim.claim_text,
                category=claim.category,
                slide_number=claim.slide_number,
                exact_quote=claim.exact_quote,
            )
        )
    return engine, session_factory, analysis_id


def _settings(**overrides):
    values = {
        "research_provider_order": ["mock_research"],
        "research_cache_enabled": False,
        "research_max_concurrency": 2,
        "research_max_tasks_per_analysis": 10,
        "research_max_analysis_time_seconds": 10,
        "research_task_timeout_seconds": 5,
        "research_max_queries_per_task": 2,
        "research_max_fetches_per_task": 2,
        "research_max_model_calls_per_task": 1,
        "research_max_results_per_query": 2,
    }
    values.update(overrides)
    return Settings(**values)


def test_research_category_routing_and_forward_looking_metadata():
    assert normalize_research_category("market_size") == "market"
    assert normalize_research_category("financials") == "financial"
    assert normalize_research_category("other") is None
    task = build_research_task(
        "analysis-1",
        "Acme",
        _claim("financials", "Acme will reach $10 million in annual revenue by 2030."),
    )
    assert task.agent == "financial"
    assert task.claim_type == "forward_looking"
    assert task.value == "$10 million"
    assert task.time_period == "by 2030"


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
def test_all_research_categories_route_to_specialists(category, expected_agent):
    task = build_research_task(
        "analysis-routing",
        "Acme",
        _claim(category, f"Acme has a verifiable {category} claim."),
    )
    assert task.agent == expected_agent


def test_unknown_category_is_stored_not_silently_dropped():
    claim = ExtractedClaim.model_construct(
        claim_id="claim-1",
        claim_text="Acme has an unsupported claim.",
        category="unknown_category",
        slide_number=2,
        exact_quote="Acme has an unsupported claim.",
    )
    engine, session_factory, analysis_id = asyncio.run(
        _create_session_factory(claim)
    )
    coordinator = ResearchCoordinator(
        settings=_settings(),
        providers={"mock_research": MockResearchProvider()},
        model_router=MockResearchModelRouter(),
        session_factory=session_factory,
    )
    asyncio.run(
        coordinator.run(
            analysis_id,
            ClaimsExtractionResult(
                document_name="acme.pdf",
                total_claims=1,
                claims=[claim],
            ),
        )
    )

    async def read_task():
        async with session_factory() as session:
            return await session.scalar(select(ResearchTaskRecord))

    task = asyncio.run(read_task())
    assert task.status == "not_researchable"
    assert task.agent == "not_researchable"
    assert "unknown_category" in task.error_message
    asyncio.run(engine.dispose())


def test_researcher_persists_only_source_grounded_findings():
    claim = _claim()
    engine, session_factory, analysis_id = asyncio.run(
        _create_session_factory(claim)
    )
    provider = MockResearchProvider()
    model_router = MockResearchModelRouter()
    events = []
    coordinator = ResearchCoordinator(
        settings=_settings(),
        providers={"mock_research": provider},
        model_router=model_router,
        session_factory=session_factory,
    )

    async def run():
        return await coordinator.run(
            analysis_id,
            ClaimsExtractionResult(
                document_name="acme.pdf",
                total_claims=1,
                claims=[claim],
            ),
            event_callback=lambda event: _record_event(events, event),
        )

    emitted = asyncio.run(run())
    assert [event.event for event in emitted] == [
        "research_agents",
        "research_agents",
        "research_agents",
    ]
    assert provider.search_calls == 2
    assert provider.fetch_calls == 1
    assert len(model_router.calls) == 1
    assert "untrusted data" in model_router.calls[0][0]
    assert "Acme serves 100 clinics." in model_router.calls[0][1]

    async def read_records():
        async with session_factory() as session:
            tasks = list(await session.scalars(select(ResearchTaskRecord)))
            findings = list(await session.scalars(select(ResearchFindingRecord)))
            return tasks, findings

    tasks, findings = asyncio.run(read_records())
    assert tasks[0].status == "evidence_found"
    assert tasks[0].query_count == 2
    assert tasks[0].fetch_count == 1
    assert tasks[0].model_call_count == 1
    assert len(findings) == 1
    assert findings[0].evidence_text == "Acme serves 100 clinics."
    assert findings[0].limitations is None
    assert events == emitted
    asyncio.run(engine.dispose())


def test_invented_evidence_is_discarded():
    claim = _claim()
    engine, session_factory, analysis_id = asyncio.run(
        _create_session_factory(claim)
    )
    coordinator = ResearchCoordinator(
        settings=_settings(),
        providers={"mock_research": MockResearchProvider()},
        model_router=MockResearchModelRouter(invented=True),
        session_factory=session_factory,
    )
    asyncio.run(
        coordinator.run(
            analysis_id,
            ClaimsExtractionResult(
                document_name="acme.pdf",
                total_claims=1,
                claims=[claim],
            ),
        )
    )

    async def read_records():
        async with session_factory() as session:
            task = await session.scalar(select(ResearchTaskRecord))
            finding_count = await session.scalar(
                select(ResearchFindingRecord.finding_id)
            )
            return task, finding_count

    task, finding_id = asyncio.run(read_records())
    assert task.status == "no_relevant_evidence"
    assert task.discarded_findings == 1
    assert finding_id is None
    asyncio.run(engine.dispose())


def test_analysis_time_budget_marks_interrupted_tasks_exhausted():
    class SlowResearchProvider(MockResearchProvider):
        async def search(self, query: str, max_results: int):
            await asyncio.sleep(2)
            return await super().search(query, max_results)

    claim = _claim()
    engine, session_factory, analysis_id = asyncio.run(
        _create_session_factory(claim)
    )
    coordinator = ResearchCoordinator(
        settings=_settings(
            research_max_analysis_time_seconds=1,
            research_task_timeout_seconds=5,
        ),
        providers={"mock_research": SlowResearchProvider()},
        model_router=MockResearchModelRouter(),
        session_factory=session_factory,
    )
    events = asyncio.run(
        coordinator.run(
            analysis_id,
            ClaimsExtractionResult(
                document_name="acme.pdf",
                total_claims=1,
                claims=[claim],
            ),
        )
    )

    async def read_task():
        async with session_factory() as session:
            return await session.scalar(select(ResearchTaskRecord))

    task = asyncio.run(read_task())
    assert task.status == "budget_exhausted"
    assert task.query_count == 1
    assert events[-1].status == "completed"
    asyncio.run(engine.dispose())


def test_research_tasks_run_concurrently_within_configured_limit():
    class ConcurrentResearchProvider(MockResearchProvider):
        def __init__(self):
            super().__init__()
            self.active = 0
            self.max_active = 0

        async def search(self, query: str, max_results: int):
            self.active += 1
            self.max_active = max(self.max_active, self.active)
            try:
                await asyncio.sleep(0.02)
                return await super().search(query, max_results)
            finally:
                self.active -= 1

    claim = _claim()
    second_claim = ExtractedClaim(
        claim_id="claim-2",
        claim_text="Acme has a 12-person founding team.",
        category="team",
        slide_number=3,
        exact_quote="Acme has a 12-person founding team.",
    )
    engine, session_factory, analysis_id = asyncio.run(
        _create_session_factory(claim)
    )

    async def add_second_claim():
        async with session_factory.begin() as session:
            session.add(
                ClaimRecord(
                    analysis_id=analysis_id,
                    claim_id=second_claim.claim_id,
                    claim_text=second_claim.claim_text,
                    category=second_claim.category,
                    slide_number=second_claim.slide_number,
                    exact_quote=second_claim.exact_quote,
                )
            )

    asyncio.run(add_second_claim())
    provider = ConcurrentResearchProvider()
    coordinator = ResearchCoordinator(
        settings=_settings(research_max_concurrency=2),
        providers={"mock_research": provider},
        model_router=MockResearchModelRouter(),
        session_factory=session_factory,
    )
    asyncio.run(
        coordinator.run(
            analysis_id,
            ClaimsExtractionResult(
                document_name="acme.pdf",
                total_claims=2,
                claims=[claim, second_claim],
            ),
        )
    )
    assert 1 < provider.max_active <= 2
    asyncio.run(engine.dispose())


async def _record_event(events, event):
    events.append(event)


@pytest.mark.live
@pytest.mark.skipif(
    __import__("os").environ.get("LIVE_RESEARCH") != "1",
    reason="Live research smoke test is opt-in; set LIVE_RESEARCH=1",
)
def test_live_research_providers_smoke():
    """Opt-in smoke test. This test is skipped unless LIVE_RESEARCH=1."""
    from app.tools.providers import build_research_providers

    settings = _settings(
        research_provider_order=["duckduckgo", "wikipedia", "sec_edgar", "tavily"],
        research_cache_enabled=False,
        research_task_timeout_seconds=20,
    )
    providers = build_research_providers(settings)
    real_calls = []
    findings = []

    async def run_live_searches():
        for name in ("duckduckgo", "wikipedia", "sec_edgar", "tavily"):
            provider = providers[name]
            if not provider.configured:
                continue
            real_calls.append(name)
            try:
                results = await provider.search("Microsoft revenue 2025", 3)
            except Exception:
                continue
            for result in results:
                if result.url and result.content:
                    findings.append(result)
                    break
            if findings:
                break

    asyncio.run(run_live_searches())
    assert real_calls, "No live research provider was configured"
    assert findings, f"Configured providers made no usable finding: {real_calls}"
    assert findings[0].url.startswith(("http://", "https://"))
    print(
        "LIVE_RESEARCH_FINDING",
        real_calls,
        findings[0].url,
        findings[0].title,
        findings[0].content[:300],
    )
