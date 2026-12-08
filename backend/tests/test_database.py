import asyncio
from sqlalchemy import inspect, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database import connection
from app.database.models import (
    AnalysisEvent,
    AnalysisRun,
    Base,
    ClaimRecord,
    ConsistencyRunRecord,
    PitchDocument,
    ResearchTaskRecord,
)


async def _test_database_initialization_and_relationship(tmp_path):
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{tmp_path / 'test.db'}",
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
        tables = await connection.run_sync(
            lambda sync_connection: inspect(sync_connection).get_table_names()
        )

    expected_tables = {
        "analyses",
        "pitch_documents",
        "analysis_claims",
        "analysis_events",
        "research_tasks",
        "research_findings",
        "sources",
        "consistency_runs",
        "consistency_findings",
    }
    assert expected_tables <= set(tables)
    assert expected_tables <= set(Base.metadata.tables)

    SessionLocal = async_sessionmaker(bind=engine, expire_on_commit=False)
    async with SessionLocal() as session:
        analysis = AnalysisRun(
            company_name="Acme",
            filename="deck.pdf",
            stored_path="/tmp/deck.pdf",
        )
        session.add(analysis)
        await session.flush()
        session.add(
            PitchDocument(
                filename="deck.pdf",
                file_path="/tmp/deck.pdf",
                analysis_id=analysis.id,
            )
        )
        await session.commit()

        await session.refresh(analysis)
        await session.refresh(analysis, attribute_names=["documents"])
        assert len(analysis.documents) == 1
        assert analysis.documents[0].analysis is analysis

    await engine.dispose()


def test_database_initialization_and_relationship(tmp_path):
    asyncio.run(_test_database_initialization_and_relationship(tmp_path))


async def _test_running_analysis_is_failed_on_startup(tmp_path, monkeypatch):
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{tmp_path / 'startup.db'}",
    )
    SessionLocal = async_sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(connection, "engine", engine)
    monkeypatch.setattr(connection, "AsyncSessionLocal", SessionLocal)

    async with engine.begin() as database_connection:
        await database_connection.run_sync(Base.metadata.create_all)
    async with SessionLocal() as session:
        analysis = AnalysisRun(
            company_name="Interrupted",
            filename="deck.pdf",
            stored_path="deck.pdf",
            status="running",
        )
        session.add(analysis)
        await session.flush()
        claim = ClaimRecord(
            analysis_id=analysis.id,
            claim_id="interrupted-claim",
            claim_text="A claim.",
            category="traction",
            slide_number=1,
            exact_quote="A claim.",
        )
        session.add(claim)
        await session.flush()
        research_task = ResearchTaskRecord(
            analysis_id=analysis.id,
            claim_id=claim.claim_id,
            agent="traction",
            status="running",
            entity="Interrupted",
            claim_type="factual",
            dedupe_key="interrupted-task",
        )
        session.add(research_task)
        await session.commit()
        analysis_id = analysis.id
        task_id = research_task.id

    await connection.init_database()

    async with SessionLocal() as session:
        analysis = await session.get(AnalysisRun, analysis_id)
        event = await session.scalar(
            select(AnalysisEvent).where(AnalysisEvent.analysis_id == analysis_id)
        )
        task = await session.get(ResearchTaskRecord, task_id)
        assert analysis.status == "failed"
        assert event.event == "analysis_failed"
        assert event.sequence == 1
        assert task.status == "research_failed"
        assert task.error_message is not None
        assert "interrupted" in task.error_message.lower()
    await engine.dispose()


def test_running_analysis_is_failed_on_startup(tmp_path, monkeypatch):
    asyncio.run(_test_running_analysis_is_failed_on_startup(tmp_path, monkeypatch))


async def _test_verification_interruption_is_recorded_on_startup(tmp_path, monkeypatch):
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{tmp_path / 'verification-interrupted.db'}",
    )
    SessionLocal = async_sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(connection, "engine", engine)
    monkeypatch.setattr(connection, "AsyncSessionLocal", SessionLocal)

    async with engine.begin() as database_connection:
        await database_connection.run_sync(Base.metadata.create_all)
    async with SessionLocal.begin() as session:
        analysis = AnalysisRun(
            company_name="Interrupted",
            filename="deck.pdf",
            stored_path="deck.pdf",
            status="running",
        )
        session.add(analysis)
        await session.flush()
        claim = ClaimRecord(
            analysis_id=analysis.id,
            claim_id="interrupted-claim",
            claim_text="A claim.",
            category="traction",
            slide_number=1,
            exact_quote="A claim.",
        )
        session.add(claim)
        session.add(
            ResearchTaskRecord(
                analysis_id=analysis.id,
                claim_id=claim.claim_id,
                agent="traction",
                status="evidence_found",
                entity="Interrupted",
                claim_type="factual",
                dedupe_key="interrupted-verification-task",
            )
        )
        session.add(
            AnalysisEvent(
                analysis_id=analysis.id,
                event="verification_agent_started",
                status="running",
                message="Verification started.",
                sequence=1,
                agent="verification_agent",
            )
        )
        analysis_id = analysis.id

    await connection.init_database()

    async with SessionLocal() as session:
        analysis = await session.get(AnalysisRun, analysis_id)
        claim = await session.scalar(
            select(ClaimRecord).where(
                ClaimRecord.analysis_id == analysis_id,
                ClaimRecord.claim_id == "interrupted-claim",
            )
        )
        events = list(
            await session.scalars(
                select(AnalysisEvent)
                .where(AnalysisEvent.analysis_id == analysis_id)
                .order_by(AnalysisEvent.sequence)
            )
        )
        assert analysis.status == "failed"
        assert [event.event for event in events] == [
            "verification_agent_started",
            "verification_agent_failed",
            "analysis_failed",
        ]
        assert events[-2].agent == "verification_agent"
        assert claim.status is None
        assert claim.confidence is None
        assert "interrupted" in claim.verification_error.lower()
    await engine.dispose()


def test_verification_interruption_is_recorded_on_startup(tmp_path, monkeypatch):
    asyncio.run(
        _test_verification_interruption_is_recorded_on_startup(tmp_path, monkeypatch)
    )


async def _test_consistency_interruption_is_recorded_on_startup(tmp_path, monkeypatch):
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{tmp_path / 'consistency-interrupted.db'}",
    )
    SessionLocal = async_sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(connection, "engine", engine)
    monkeypatch.setattr(connection, "AsyncSessionLocal", SessionLocal)

    async with engine.begin() as database_connection:
        await database_connection.run_sync(Base.metadata.create_all)
    async with SessionLocal.begin() as session:
        analysis = AnalysisRun(
            company_name="Interrupted",
            filename="deck.pdf",
            stored_path="deck.pdf",
            status="running",
        )
        session.add(analysis)
        await session.flush()
        run = ConsistencyRunRecord(
            analysis_id=analysis.id,
            status="running",
            summary={},
        )
        session.add(run)
        session.add(
            AnalysisEvent(
                analysis_id=analysis.id,
                event="consistency_agent_started",
                status="running",
                message="Consistency started.",
                sequence=1,
                agent="consistency_agent",
            )
        )
        await session.flush()
        analysis_id = analysis.id
        run_id = run.id

    await connection.init_database()

    async with SessionLocal() as session:
        analysis = await session.get(AnalysisRun, analysis_id)
        run = await session.get(ConsistencyRunRecord, run_id)
        events = list(
            await session.scalars(
                select(AnalysisEvent)
                .where(AnalysisEvent.analysis_id == analysis_id)
                .order_by(AnalysisEvent.sequence)
            )
        )
        assert analysis.status == "failed"
        assert run.status == "interrupted"
        assert run.finished_at is not None
        assert [event.event for event in events] == [
            "consistency_agent_started",
            "consistency_agent_failed",
            "analysis_failed",
        ]
    await engine.dispose()


def test_consistency_interruption_is_recorded_on_startup(tmp_path, monkeypatch):
    asyncio.run(
        _test_consistency_interruption_is_recorded_on_startup(tmp_path, monkeypatch)
    )


async def _test_pre_integration_database_is_upgraded_on_startup(
    tmp_path,
    monkeypatch,
):
    database_path = tmp_path / "before-verification-and-consistency.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{database_path}")
    SessionLocal = async_sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(connection, "engine", engine)
    monkeypatch.setattr(connection, "AsyncSessionLocal", SessionLocal)

    async with engine.begin() as database_connection:
        await database_connection.execute(
            text(
                "CREATE TABLE analysis_claims ("
                "id VARCHAR(36) PRIMARY KEY, analysis_id VARCHAR(36), "
                "claim_id VARCHAR(100), claim_text TEXT, category VARCHAR(40), "
                "slide_number INTEGER, exact_quote TEXT, context TEXT)"
            )
        )
        await database_connection.execute(
            text(
                "INSERT INTO analysis_claims (id, analysis_id, claim_id, claim_text, "
                "category, slide_number, exact_quote, context) VALUES "
                "('legacy-claim-row', 'legacy-analysis', 'claim-1', 'A stored claim', "
                "'traction', 1, 'A stored claim', NULL)"
            )
        )
        await database_connection.execute(
            text(
                "CREATE TABLE analysis_events ("
                "id INTEGER PRIMARY KEY, analysis_id VARCHAR(36), event VARCHAR(40), "
                "status VARCHAR(20), message TEXT, sequence INTEGER, timestamp DATETIME)"
            )
        )
        await database_connection.execute(
            text(
                "INSERT INTO analysis_events (id, analysis_id, event, status, message, "
                "sequence, timestamp) VALUES (1, 'legacy-analysis', 'legacy_event', "
                "'completed', 'Preserve this event', 1, CURRENT_TIMESTAMP)"
            )
        )
        await database_connection.execute(
            text(
                "CREATE TABLE consistency_findings ("
                "finding_id VARCHAR(64) PRIMARY KEY, run_id VARCHAR(36), "
                "analysis_id VARCHAR(36), claim_id VARCHAR(100), kind VARCHAR(24), "
                "category VARCHAR(40), severity VARCHAR(16), title VARCHAR(240), "
                "description TEXT, related_claim_ids JSON, "
                "related_verification_result_ids JSON, supporting_finding_ids JSON, "
                "evidence_references JSON, why_it_matters TEXT, confidence FLOAT, "
                "recommended_human_review_action TEXT, created_at DATETIME)"
            )
        )
        await database_connection.execute(
            text(
                "INSERT INTO consistency_findings (finding_id, run_id, analysis_id, "
                "claim_id, kind, category, severity, title, description, "
                "related_claim_ids, related_verification_result_ids, "
                "supporting_finding_ids, evidence_references, why_it_matters, "
                "confidence, recommended_human_review_action, created_at) "
                "VALUES ('legacy-finding', 'legacy-run', 'legacy-analysis', "
                "'claim-1', 'inconsistency', 'conflicting_evidence', 'medium', "
                "'Legacy', 'Legacy finding', '[]', '[]', '[]', '[]', 'Review', "
                "0.5, 'Review it', CURRENT_TIMESTAMP)"
            )
        )

    await connection.init_database()

    async with engine.connect() as database_connection:
        columns_by_table = await database_connection.run_sync(
            lambda sync_connection: {
                table_name: {
                    column["name"]
                    for column in inspect(sync_connection).get_columns(table_name)
                }
                for table_name in (
                    "analysis_claims",
                    "analysis_events",
                    "verification_results",
                    "consistency_runs",
                    "consistency_findings",
                )
            }
        )
        await database_connection.execute(
            text(
                "INSERT INTO consistency_runs (id, analysis_id, status, started_at, "
                "finished_at, summary, error_message) VALUES "
                "('upgraded-run', 'legacy-analysis', 'completed', "
                "'2026-01-01 00:00:00', '2026-01-01 00:01:00', '{}', NULL)"
            )
        )
        persisted_run = (
            await database_connection.execute(
                text(
                    "SELECT status, started_at, finished_at FROM consistency_runs "
                    "WHERE id = 'upgraded-run'"
                )
            )
        ).one()
        preserved_claim = (
            await database_connection.execute(
                text(
                    "SELECT claim_id, status, confidence, verification_error "
                    "FROM analysis_claims WHERE id = 'legacy-claim-row'"
                )
            )
        ).one()
        preserved_event = (
            await database_connection.execute(
                text(
                    "SELECT event, agent, claim_id FROM analysis_events WHERE id = 1"
                )
            )
        ).one()
        migrated = (
            await database_connection.execute(
                text(
                    "SELECT rule_id, is_red_flag, assessment_status, evidence_ids, "
                    "slide_numbers, quoted_text FROM consistency_findings "
                    "WHERE finding_id = 'legacy-finding'"
                )
            )
        ).one()
    assert {
        "status",
        "confidence",
        "verification_error",
    } <= columns_by_table["analysis_claims"]
    assert {"agent", "claim_id"} <= columns_by_table["analysis_events"]
    assert {
        "id",
        "analysis_id",
        "claim_id",
        "status",
        "confidence",
        "rationale",
        "evidence_ids",
        "limitations",
        "verdict_source",
        "needs_human_review_reason",
        "check_trace",
        "verifier_output",
        "critic_output",
        "created_at",
    } <= columns_by_table["verification_results"]
    assert {
        "id",
        "analysis_id",
        "status",
        "started_at",
        "finished_at",
        "summary",
        "error_message",
    } <= columns_by_table["consistency_runs"]
    assert persisted_run.status == "completed"
    assert persisted_run.started_at is not None
    assert persisted_run.finished_at is not None
    assert {
        "rule_id",
        "is_red_flag",
        "assessment_status",
        "evidence_ids",
        "slide_numbers",
        "quoted_text",
    } <= columns_by_table["consistency_findings"]
    assert preserved_claim.claim_id == "claim-1"
    assert preserved_claim.status is None
    assert preserved_claim.confidence is None
    assert preserved_claim.verification_error is None
    assert preserved_event.event == "legacy_event"
    assert preserved_event.agent is None
    assert preserved_event.claim_id is None
    assert migrated.rule_id == "legacy_consistency"
    assert migrated.is_red_flag == 0
    assert migrated.assessment_status == "possible_inconsistency"
    assert migrated.evidence_ids == "[]"
    assert migrated.slide_numbers == "[]"
    assert migrated.quoted_text == "[]"
    await engine.dispose()


def test_pre_integration_database_is_upgraded_on_startup(tmp_path, monkeypatch):
    asyncio.run(
        _test_pre_integration_database_is_upgraded_on_startup(tmp_path, monkeypatch)
    )


async def _test_additive_verification_schema_upgrade():
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as database_connection:
        await database_connection.execute(
            text(
                "CREATE TABLE analysis_claims ("
                "id VARCHAR(36) PRIMARY KEY, analysis_id VARCHAR(36), "
                "claim_id VARCHAR(100), claim_text TEXT, category VARCHAR(40), "
                "slide_number INTEGER, exact_quote TEXT, context TEXT)"
            )
        )
        await database_connection.execute(
            text(
                "CREATE TABLE analysis_events ("
                "id INTEGER PRIMARY KEY, analysis_id VARCHAR(36), event VARCHAR(40), "
                "status VARCHAR(20), message TEXT, sequence INTEGER, timestamp DATETIME)"
            )
        )
        await database_connection.run_sync(connection._ensure_integration_columns)
        claim_columns = await database_connection.run_sync(
            lambda sync_connection: {
                column["name"]
                for column in inspect(sync_connection).get_columns("analysis_claims")
            }
        )
        event_columns = await database_connection.run_sync(
            lambda sync_connection: {
                column["name"]
                for column in inspect(sync_connection).get_columns("analysis_events")
            }
        )
    assert {"status", "confidence", "verification_error"} <= claim_columns
    assert {"agent", "claim_id"} <= event_columns
    await engine.dispose()


def test_additive_verification_schema_upgrade():
    asyncio.run(_test_additive_verification_schema_upgrade())
