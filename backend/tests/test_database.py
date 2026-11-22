import asyncio
from sqlalchemy import inspect, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database import connection
from app.database.models import (
    AnalysisEvent,
    AnalysisRun,
    Base,
    ClaimRecord,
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
