import asyncio
import socket
import uuid
from datetime import datetime, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.api.analyses import router
from app.core.config import Settings
from app.database.connection import get_session
from app.database.models import (
    AnalysisRun,
    Base,
    ClaimRecord,
    ConsistencyFindingRecord,
    ConsistencyRunRecord,
    ResearchFindingRecord,
    ResearchSourceRecord,
    ResearchTaskRecord,
    VerificationResultRecord,
)
from app.schemas.consistency import (
    ConsistencyEvidenceReference,
    ConsistencyFinding,
    MetricRelationship,
)
from app.schemas.verification import VerificationSummary
from app.services import consistency_runner
from app.services.consistency_persistence import persist_consistency_finding
from app.services.consistency_runner import ConsistencyCoordinator


@pytest.fixture(autouse=True)
def forbid_network(monkeypatch):
    socketpair_depth = 0
    original_connect = socket.socket.connect
    original_connect_ex = socket.socket.connect_ex
    original_socketpair = socket.socketpair

    def reject(*_args, **_kwargs):
        raise AssertionError("Automated consistency tests must not use the network.")

    def guarded_connect(sock, address):
        if socketpair_depth:
            return original_connect(sock, address)
        reject(address)

    def guarded_connect_ex(sock, address):
        if socketpair_depth:
            return original_connect_ex(sock, address)
        reject(address)

    def guarded_socketpair(*args, **kwargs):
        nonlocal socketpair_depth
        socketpair_depth += 1
        try:
            return original_socketpair(*args, **kwargs)
        finally:
            socketpair_depth -= 1

    monkeypatch.setattr(socket, "create_connection", reject)
    monkeypatch.setattr(socket, "getaddrinfo", reject)
    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded_connect_ex)
    monkeypatch.setattr(socket, "socketpair", guarded_socketpair)


@pytest.fixture
def session_factory():
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine.sync_engine, "connect")
    def enable_foreign_keys(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    async def create_tables():
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

    asyncio.run(create_tables())
    factory = async_sessionmaker(engine, expire_on_commit=False)
    yield factory
    asyncio.run(engine.dispose())


@pytest.fixture
def api_client(session_factory):
    app = FastAPI()
    app.include_router(router)

    async def override_session():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    with TestClient(app) as client:
        yield client


class SameMetricRouter:
    def __init__(
        self,
        fail_pairs=frozenset(),
        *,
        same_metric=True,
        same_scope=True,
        same_milestone=False,
    ):
        self.fail_pairs = set(fail_pairs)
        self.same_metric = same_metric
        self.same_scope = same_scope
        self.same_milestone = same_milestone
        self.calls = []

    async def complete_json(self, _system, prompt, schema):
        import json

        payload = json.loads(prompt.split("\n", 1)[1])
        pair = frozenset(
            (payload["claim_a"]["claim_id"], payload["claim_b"]["claim_id"])
        )
        self.calls.append(pair)
        if pair in self.fail_pairs:
            raise RuntimeError("mock semantic check failure")
        assert schema is MetricRelationship
        return MetricRelationship(
            same_metric=self.same_metric,
            same_scope=self.same_scope,
            same_milestone=self.same_milestone,
        )


def _verification_summary(claim_count: int) -> VerificationSummary:
    return VerificationSummary(
        status="completed",
        total_claims=claim_count,
        verified=claim_count,
        failed=0,
        pending=0,
        skipped=0,
        by_status={"supported": claim_count},
    )


def _seed_analysis(
    session_factory,
    claim_specs,
    *,
    verification_statuses=None,
    with_finding=False,
):
    verification_statuses = verification_statuses or {}

    async def seed():
        async with session_factory.begin() as session:
            analysis = AnalysisRun(
                company_name="Northstar",
                filename="deck.pdf",
                stored_path="deck.pdf",
                status="completed",
            )
            session.add(analysis)
            await session.flush()
            analysis_id = analysis.id
            claim_rows = []
            task_rows = []
            for claim_id, text, category, metric, period in claim_specs:
                claim = ClaimRecord(
                    analysis_id=analysis_id,
                    claim_id=claim_id,
                    claim_text=text,
                    category=category,
                    slide_number=len(claim_rows) + 1,
                    exact_quote=text,
                )
                session.add(claim)
                claim_rows.append(claim)
            await session.flush()
            for claim, spec in zip(claim_rows, claim_specs):
                claim_id, _text, _category, metric, period = spec
                task = ResearchTaskRecord(
                    analysis_id=analysis_id,
                    claim_id=claim_id,
                    agent="financial",
                    status="evidence_found" if with_finding else "no_relevant_evidence",
                    entity="Northstar",
                    metric=metric,
                    time_period=period,
                    claim_type="factual",
                    dedupe_key=uuid.uuid4().hex,
                )
                session.add(task)
                task_rows.append(task)
            await session.flush()

            finding_id = None
            if with_finding:
                source = ResearchSourceRecord(
                    normalized_url="https://news.example.com/story",
                    url="https://news.example.com/story",
                    title="Northstar report",
                    source_type="news",
                    retrieved_at=datetime(2025, 1, 16, 12, 0, tzinfo=timezone.utc),
                    content_hash="a" * 64,
                    credibility="high",
                    credibility_reason="Established publication.",
                    content="Northstar reported $2 million in revenue.",
                )
                session.add(source)
                await session.flush()
                finding = ResearchFindingRecord(
                    finding_id=str(uuid.uuid4()),
                    analysis_id=analysis_id,
                    claim_id=claim_rows[0].claim_id,
                    task_id=task_rows[0].id,
                    source_id=source.id,
                    agent_name="financial",
                    finding_summary="Revenue report.",
                    evidence_text="Northstar reported $2 million in revenue.",
                    stance="contradicts",
                    stance_rationale="The amount differs.",
                    source_title=source.title,
                    source_url=source.url,
                    source_type=source.source_type,
                    publication_date="2025-01-01",
                    retrieved_at=source.retrieved_at,
                    relevance=0.9,
                    credibility="high",
                    credibility_reason=source.credibility_reason,
                    research_status="evidence_found",
                )
                session.add(finding)
                await session.flush()
                finding_id = finding.finding_id

            result_ids = {}
            for claim in claim_rows:
                status = verification_statuses.get(claim.claim_id)
                if status is None:
                    continue
                evidence_ids = (
                    [finding_id]
                    if status in {"contradicted", "needs_review"} and finding_id
                    else []
                )
                result = VerificationResultRecord(
                    analysis_id=analysis_id,
                    claim_id=claim.claim_id,
                    status=status,
                    confidence=0.75,
                    rationale=f"Stored verifier result: {status}.",
                    evidence_ids=evidence_ids,
                    limitations=[],
                    verdict_source="system",
                    needs_human_review_reason=None,
                    check_trace={},
                    verifier_output={},
                    critic_output=None,
                )
                session.add(result)
                await session.flush()
                result_ids[claim.claim_id] = result.id
        return analysis_id, finding_id, result_ids

    return asyncio.run(seed())


def _coordinator(session_factory, model_router=None):
    settings = Settings(
        research_max_concurrency=2,
        research_max_tasks_per_analysis=100,
        research_task_timeout_seconds=5,
    )
    return ConsistencyCoordinator(
        settings=settings,
        model_router=model_router or SameMetricRouter(),
        session_factory=session_factory,
    )


def test_conflicting_revenue_figures_are_flagged(session_factory):
    analysis_id, _finding_id, _result_ids = _seed_analysis(
        session_factory,
        [
            ("claim-a", "Revenue was $5 million in FY2024.", "financial", "revenue", "FY2024"),
            ("claim-b", "Revenue was $8 million in FY2024.", "financial", "revenue", "FY2024"),
        ],
    )
    summary, _events = asyncio.run(
        _coordinator(session_factory).run(analysis_id, _verification_summary(2))
    )

    async def load():
        async with session_factory() as session:
            return list(
                await session.scalars(
                    select(ConsistencyFindingRecord).where(
                        ConsistencyFindingRecord.analysis_id == analysis_id
                    )
                )
            )

    findings = asyncio.run(load())
    assert summary.status == "completed"
    numeric = next(
        finding
        for finding in findings
        if finding.rule_id == "contradictory_financial_figures"
    )
    assert numeric.assessment_status == "confirmed_inconsistency"
    assert numeric.category == "financial_inconsistency"
    assert set(numeric.related_claim_ids) == {"claim-a", "claim-b"}
    assert len(numeric.evidence_references) == 2
    assert all(
        reference["kind"] == "pitch_deck_claim"
        for reference in numeric.evidence_references
    )


def test_conflicting_customer_counts_are_flagged(session_factory):
    analysis_id, _finding_id, _result_ids = _seed_analysis(
        session_factory,
        [
            ("claim-a", "We served 1,000 customers in FY2024.", "traction", "customers", "FY2024"),
            ("claim-b", "We served 1,500 customers in FY2024.", "traction", "customers", "FY2024"),
        ],
    )
    summary, _events = asyncio.run(
        _coordinator(session_factory).run(analysis_id, _verification_summary(2))
    )
    assert summary.red_flag_count >= 1
    async def read_traction_flag():
        async with session_factory() as session:
            return await session.scalar(
                select(ConsistencyFindingRecord).where(
                    ConsistencyFindingRecord.analysis_id == analysis_id,
                    ConsistencyFindingRecord.rule_id
                    == "contradictory_traction_figures",
                )
            )

    record = asyncio.run(read_traction_flag())
    assert record is not None
    assert record.assessment_status == "confirmed_inconsistency"


def test_traction_figures_for_different_periods_are_not_confirmed(
    session_factory,
):
    analysis_id, _finding_id, _result_ids = _seed_analysis(
        session_factory,
        [
            ("claim-a", "We served 1,000 customers in FY2024.", "traction", "customers", "FY2024"),
            ("claim-b", "We served 1,500 customers in FY2025.", "traction", "customers", "FY2025"),
        ],
    )
    asyncio.run(
        _coordinator(session_factory).run(analysis_id, _verification_summary(2))
    )

    async def read_traction_flag():
        async with session_factory() as session:
            return await session.scalar(
                select(ConsistencyFindingRecord).where(
                    ConsistencyFindingRecord.analysis_id == analysis_id,
                    ConsistencyFindingRecord.rule_id
                    == "contradictory_traction_figures",
                )
            )

    assert asyncio.run(read_traction_flag()) is None


@pytest.mark.parametrize(
    ("rule_id", "specs", "router"),
    [
        (
            "contradictory_financial_figures",
            [
                ("claim-a", "Revenue was $5 million in FY2024.", "financial", "revenue", "FY2024"),
                ("claim-b", "Revenue was $8 million in FY2024.", "financial", "revenue", "FY2024"),
            ],
            SameMetricRouter(),
        ),
        (
            "inconsistent_milestone_dates",
            [
                ("claim-a", "Northstar launched in 2024.", "traction", "milestone", None),
                ("claim-b", "Northstar launched in 2025.", "traction", "milestone", None),
            ],
            SameMetricRouter(same_milestone=True),
        ),
    ],
)
def test_disabled_registry_rule_suppresses_its_finding(
    session_factory,
    monkeypatch,
    rule_id,
    specs,
    router,
):
    analysis_id, _finding_id, _result_ids = _seed_analysis(session_factory, specs)
    original_rule = consistency_runner.red_flag_rule

    def disabled_rule(candidate_rule_id):
        rule = original_rule(candidate_rule_id)
        if candidate_rule_id == rule_id:
            return rule.model_copy(update={"enabled": False})
        return rule

    monkeypatch.setattr(consistency_runner, "red_flag_rule", disabled_rule)
    asyncio.run(
        _coordinator(session_factory, router).run(
            analysis_id,
            _verification_summary(2),
        )
    )

    async def read_rule_finding():
        async with session_factory() as session:
            return await session.scalar(
                select(ConsistencyFindingRecord).where(
                    ConsistencyFindingRecord.analysis_id == analysis_id,
                    ConsistencyFindingRecord.rule_id == rule_id,
                )
            )

    assert asyncio.run(read_rule_finding()) is None


def test_different_dates_for_same_milestone_are_flagged(session_factory):
    analysis_id, _finding_id, _result_ids = _seed_analysis(
        session_factory,
        [
            ("claim-a", "Northstar launched its clinic platform in 2024.", "traction", "milestone", None),
            ("claim-b", "Northstar launched its clinic platform in 2025.", "traction", "milestone", None),
        ],
    )
    summary, _events = asyncio.run(
        _coordinator(
            session_factory,
            SameMetricRouter(same_milestone=True),
        ).run(analysis_id, _verification_summary(2))
    )
    assert summary.red_flag_count >= 1
    async def load():
        async with session_factory() as session:
            return list(
                await session.scalars(
                    select(ConsistencyFindingRecord).where(
                        ConsistencyFindingRecord.analysis_id == analysis_id
                    )
                )
            )

    records = asyncio.run(load())
    record = next(
        item for item in records
        if item.rule_id == "inconsistent_milestone_dates"
    )
    assert record.category == "timeline_inconsistency"
    assert record.assessment_status == "confirmed_inconsistency"


@pytest.mark.parametrize(
    "relationship",
    [
        {"same_scope": False},
        {"same_metric": False},
    ],
)
def test_different_metric_or_geographic_scope_is_not_flagged(
    session_factory,
    relationship,
):
    analysis_id, _finding_id, _result_ids = _seed_analysis(
        session_factory,
        [
            ("claim-a", "Revenue in India was $5 million in FY2024.", "financial", "revenue", "FY2024"),
            ("claim-b", "Revenue was $8 million in FY2024.", "financial", "revenue", "FY2024"),
        ],
    )
    summary, _events = asyncio.run(
        _coordinator(
            session_factory,
            SameMetricRouter(**relationship),
        ).run(analysis_id, _verification_summary(2))
    )
    async def load():
        async with session_factory() as session:
            return list(
                await session.scalars(
                    select(ConsistencyFindingRecord).where(
                        ConsistencyFindingRecord.analysis_id == analysis_id
                    )
                )
            )

    assert not any(
        item.assessment_status == "confirmed_inconsistency"
        for item in asyncio.run(load())
    )


@pytest.mark.parametrize(
    "specs",
    [
        [
            ("claim-a", "Revenue was $5 million in FY2024.", "financial", "revenue", "FY2024"),
            ("claim-b", "Revenue was $8 million in FY2025.", "financial", "revenue", "FY2025"),
        ],
        [
            ("claim-a", "Revenue was USD 5 million in FY2024.", "financial", "revenue", "FY2024"),
            ("claim-b", "Revenue was EUR 8 million in FY2024.", "financial", "revenue", "FY2024"),
        ],
        [
            ("claim-a", "We served 1,000 users in FY2024.", "traction", "users", "FY2024"),
            ("claim-b", "We served 1,500 customers in FY2024.", "traction", "customers", "FY2024"),
        ],
    ],
)
def test_period_currency_and_unit_differences_are_not_flagged(
    session_factory,
    specs,
):
    analysis_id, _finding_id, _result_ids = _seed_analysis(session_factory, specs)
    summary, _events = asyncio.run(
        _coordinator(session_factory).run(analysis_id, _verification_summary(2))
    )
    async def load():
        async with session_factory() as session:
            return list(
                await session.scalars(
                    select(ConsistencyFindingRecord).where(
                        ConsistencyFindingRecord.analysis_id == analysis_id
                    )
                )
            )

    assert not any(
        item.assessment_status == "confirmed_inconsistency"
        for item in asyncio.run(load())
    )


def test_missing_evidence_creates_coverage_warning_not_contradiction(session_factory):
    analysis_id, _finding_id, _result_ids = _seed_analysis(
        session_factory,
        [("claim-a", "Revenue will reach $5 million.", "financial", "revenue", None)],
        verification_statuses={"claim-a": "unverifiable"},
    )
    summary, _events = asyncio.run(
        _coordinator(session_factory).run(analysis_id, _verification_summary(1))
    )
    async def load():
        async with session_factory() as session:
            return list(
                await session.scalars(
                    select(ConsistencyFindingRecord).where(
                        ConsistencyFindingRecord.analysis_id == analysis_id
                    )
                )
            )

    findings = asyncio.run(load())
    assert summary.coverage_warning_count >= 1
    assert any(item.kind == "coverage_warning" for item in findings)
    assert all(
        item.assessment_status != "confirmed_inconsistency"
        for item in findings
    )
    assert all(item.kind != "inconsistency" for item in findings)


def test_stored_verification_conflict_has_valid_finding_references(session_factory):
    analysis_id, finding_id, _result_ids = _seed_analysis(
        session_factory,
        [("claim-a", "Revenue was $5 million.", "financial", "revenue", None)],
        verification_statuses={"claim-a": "contradicted"},
        with_finding=True,
    )
    summary, _events = asyncio.run(
        _coordinator(session_factory).run(analysis_id, _verification_summary(1))
    )
    async def load():
        async with session_factory() as session:
            return list(await session.scalars(
                select(ConsistencyFindingRecord).where(
                    ConsistencyFindingRecord.analysis_id == analysis_id
                )
            ))

    records = asyncio.run(load())
    record = next(
        item for item in records
        if item.rule_id == "stored_research_conflict"
    )
    assert summary.red_flag_count >= 1
    assert record.supporting_finding_ids == [finding_id]
    assert record.assessment_status == "possible_inconsistency"
    evidence = record.evidence_references[1]
    assert evidence["finding_id"] == finding_id
    assert evidence["source_url"] == "https://news.example.com/story"


def test_rerun_replaces_findings_without_duplicates(session_factory):
    analysis_id, _finding_id, _result_ids = _seed_analysis(
        session_factory,
        [
            ("claim-a", "Revenue was $5 million in FY2024.", "financial", "revenue", "FY2024"),
            ("claim-b", "Revenue was $8 million in FY2024.", "financial", "revenue", "FY2024"),
        ],
    )
    coordinator = _coordinator(session_factory)
    asyncio.run(coordinator.run(analysis_id, _verification_summary(2)))
    first_ids = asyncio.run(_read_issue_ids(session_factory, analysis_id))
    asyncio.run(coordinator.run(analysis_id, _verification_summary(2)))
    second_ids = asyncio.run(_read_issue_ids(session_factory, analysis_id))
    assert first_ids == second_ids


async def _read_issue_ids(session_factory, analysis_id):
    async with session_factory() as session:
        records = list(
            await session.scalars(
                select(ConsistencyFindingRecord).where(
                    ConsistencyFindingRecord.analysis_id == analysis_id
                )
            )
        )
    assert records
    return sorted(record.finding_id for record in records)


def test_partial_pair_failure_keeps_successful_findings(session_factory):
    specs = [
        ("claim-a", "Revenue was $5 million in FY2024.", "financial", "revenue", "FY2024"),
        ("claim-b", "Revenue was $8 million in FY2024.", "financial", "revenue", "FY2024"),
        ("claim-c", "Revenue was $9 million in FY2024.", "financial", "revenue", "FY2024"),
    ]
    analysis_id, _finding_id, _result_ids = _seed_analysis(session_factory, specs)
    router = SameMetricRouter(fail_pairs={frozenset(("claim-a", "claim-b"))})
    summary, _events = asyncio.run(
        _coordinator(session_factory, router).run(
            analysis_id,
            _verification_summary(3),
        )
    )
    assert summary.status == "partial"
    assert summary.failed_checks == 1
    assert summary.red_flag_count >= 2
    assert summary.coverage_warning_count >= 1


def test_consistency_and_red_flag_api_responses_and_unknown_analysis(
    session_factory,
    api_client,
):
    analysis_id, _finding_id, _result_ids = _seed_analysis(
        session_factory,
        [
            ("claim-a", "Revenue was $5 million in FY2024.", "financial", "revenue", "FY2024"),
            ("claim-b", "Revenue was $8 million in FY2024.", "financial", "revenue", "FY2024"),
        ],
    )
    asyncio.run(
        _coordinator(session_factory).run(analysis_id, _verification_summary(2))
    )
    assert api_client.get("/api/analyses/unknown/consistency").status_code == 404
    assert api_client.get("/api/analyses/unknown/red-flags").status_code == 404
    consistency = api_client.get(
        f"/api/analyses/{analysis_id}/consistency"
    )
    red_flags = api_client.get(
        f"/api/analyses/{analysis_id}/red-flags"
    )
    assert consistency.status_code == 200
    assert consistency.json()["run"]["status"] == "completed"
    assert len(consistency.json()["findings"]) >= 1
    assert red_flags.status_code == 200
    assert any(
        item["rule_id"] == "contradictory_financial_figures"
        and item["assessment_status"] == "confirmed_inconsistency"
        for item in red_flags.json()["red_flags"]
    )


def test_persistence_rejects_unknown_claim_and_finding_references(session_factory):
    analysis_id, _finding_id, _result_ids = _seed_analysis(
        session_factory,
        [("claim-a", "Revenue was $5 million.", "financial", "revenue", None)],
    )

    async def check_invalid_references():
        async with session_factory.begin() as session:
            run = ConsistencyRunRecord(
                analysis_id=analysis_id,
                status="running",
                summary={},
            )
            session.add(run)
            await session.flush()
            base = ConsistencyFinding(
                finding_id="invalid-test-id",
                rule_id="research_coverage_limitation",
                assessment_status="coverage_warning",
                kind="coverage_warning",
                category="research_coverage_limitation",
                severity="low",
                title="Coverage warning",
                description="Evidence coverage could not establish this claim.",
                related_claim_ids=["claim-a"],
                evidence_references=[
                    ConsistencyEvidenceReference(
                        kind="pitch_deck_claim",
                        claim_id="claim-a",
                        excerpt="Revenue was $5 million.",
                        slide_number=1,
                    )
                ],
                why_it_matters="Absence of evidence is not evidence of absence.",
                confidence=0.9,
                recommended_human_review_action="Request supporting documentation.",
            )
            with pytest.raises(ValueError, match="claims outside this analysis"):
                await persist_consistency_finding(
                    session,
                    run,
                    base.model_copy(update={"related_claim_ids": ["invented-claim"]}),
                )
            with pytest.raises(ValueError, match="evidence outside this analysis"):
                await persist_consistency_finding(
                    session,
                    run,
                    base.model_copy(update={"supporting_finding_ids": ["invented-finding"]}),
                )

    asyncio.run(check_invalid_references())


def test_persistence_requires_evidence_reference_for_each_supporting_finding(
    session_factory,
):
    analysis_id, finding_id, _result_ids = _seed_analysis(
        session_factory,
        [("claim-a", "Revenue was $5 million.", "financial", "revenue", None)],
        with_finding=True,
    )

    async def check_missing_reference():
        async with session_factory.begin() as session:
            run = ConsistencyRunRecord(
                analysis_id=analysis_id,
                status="running",
                summary={},
            )
            session.add(run)
            await session.flush()
            issue = ConsistencyFinding(
                finding_id="missing-reference-id",
                rule_id="stored_research_conflict",
                assessment_status="possible_inconsistency",
                kind="inconsistency",
                category="conflicting_evidence",
                severity="medium",
                title="Conflicting evidence",
                description="Stored evidence conflicts with the claim.",
                related_claim_ids=["claim-a"],
                supporting_finding_ids=[finding_id],
                evidence_references=[
                    ConsistencyEvidenceReference(
                        kind="pitch_deck_claim",
                        claim_id="claim-a",
                        excerpt="Revenue was $5 million.",
                        slide_number=1,
                    )
                ],
                why_it_matters="The discrepancy should be reviewed.",
                confidence=0.8,
                recommended_human_review_action="Review the source.",
            )
            with pytest.raises(
                ValueError,
                match="Every supporting finding must have an evidence reference",
            ):
                await persist_consistency_finding(session, run, issue)

    asyncio.run(check_missing_reference())


def test_consistency_waits_for_terminal_verification(session_factory):
    analysis_id, _finding_id, _result_ids = _seed_analysis(
        session_factory,
        [("claim-a", "Revenue was $5 million.", "financial", "revenue", None)],
    )
    running = _verification_summary(1).model_copy(update={"status": "running"})
    summary, events = asyncio.run(_coordinator(session_factory).run(analysis_id, running))
    assert summary.status == "skipped"
    assert [event.event for event in events] == ["consistency_agent_completed"]
    async def read_run():
        async with session_factory() as session:
            return await session.scalar(
                select(ConsistencyRunRecord).where(
                    ConsistencyRunRecord.analysis_id == analysis_id
                )
            )

    assert asyncio.run(read_run()) is None
