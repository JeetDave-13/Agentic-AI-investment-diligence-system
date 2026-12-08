from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy import func, inspect, select, text, update
from sqlalchemy.engine import Connection

from app.core.config import get_settings
from app.graph.events import create_progress_event

_settings = get_settings()


def _async_database_url(database_url: str) -> str:
    if database_url.startswith("sqlite:///"):
        return database_url.replace("sqlite:///", "sqlite+aiosqlite:///", 1)
    if database_url.startswith("sqlite://"):
        return database_url.replace("sqlite://", "sqlite+aiosqlite://", 1)
    return database_url


_connect_args = (
    {"check_same_thread": False}
    if _async_database_url(_settings.database_url).startswith("sqlite")
    else {}
)

engine: AsyncEngine = create_async_engine(
    _async_database_url(_settings.database_url),
    connect_args=_connect_args,
)
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    autoflush=False,
    expire_on_commit=False,
)

# Keep this name available to existing imports while the implementation is async.
SessionLocal = AsyncSessionLocal


async def get_session() -> AsyncIterator[AsyncSession]:
    async with AsyncSessionLocal() as session:
        yield session


async def init_database() -> None:
    from app.database.models import (
        AnalysisEvent,
        AnalysisRun,
        Base,
        ConsistencyRunRecord,
        ResearchTaskRecord,
    )

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
        await connection.run_sync(_ensure_integration_columns)

    async with AsyncSessionLocal.begin() as session:
        from app.database.models import ClaimRecord

        interrupted = list(
            await session.scalars(
                select(AnalysisRun).where(AnalysisRun.status == "running")
            )
        )
        for analysis in interrupted:
            sequence = (
                await session.scalar(
                    select(func.max(AnalysisEvent.sequence)).where(
                        AnalysisEvent.analysis_id == analysis.id
                    )
                )
                or 0
            ) + 1
            verification_started = await session.scalar(
                select(AnalysisEvent.id).where(
                    AnalysisEvent.analysis_id == analysis.id,
                    AnalysisEvent.event == "verification_agent_started",
                ).limit(1)
            )
            consistency_started = await session.scalar(
                select(AnalysisEvent.id).where(
                    AnalysisEvent.analysis_id == analysis.id,
                    AnalysisEvent.event == "consistency_agent_started",
                ).limit(1)
            )
            if consistency_started is not None:
                consistency_failed = create_progress_event(
                    analysis_id=analysis.id,
                    event="consistency_agent_failed",
                    status="failed",
                    message="Consistency analysis was interrupted by an application restart.",
                    sequence=sequence,
                    agent="consistency_agent",
                )
                consistency_run = await session.scalar(
                    select(ConsistencyRunRecord).where(
                        ConsistencyRunRecord.analysis_id == analysis.id,
                        ConsistencyRunRecord.status == "running",
                    )
                )
                if consistency_run is not None:
                    consistency_run.status = "interrupted"
                    consistency_run.finished_at = consistency_failed.timestamp
                    consistency_run.error_message = (
                        "Consistency analysis was interrupted by an application restart."
                    )
                    consistency_run.summary = {
                        **(consistency_run.summary or {}),
                        "failed_checks": 1,
                    }
                session.add(
                    AnalysisEvent(
                        analysis_id=consistency_failed.analysis_id,
                        event=consistency_failed.event,
                        status=consistency_failed.status,
                        message=consistency_failed.message,
                        sequence=consistency_failed.sequence,
                        agent=consistency_failed.agent,
                        claim_id=consistency_failed.claim_id,
                        timestamp=consistency_failed.timestamp,
                    )
                )
                sequence += 1
            if verification_started is not None:
                verification_failed = create_progress_event(
                    analysis_id=analysis.id,
                    event="verification_agent_failed",
                    status="failed",
                    message="Verification was interrupted by an application restart.",
                    sequence=sequence,
                    agent="verification_agent",
                )
                session.add(
                    AnalysisEvent(
                        analysis_id=verification_failed.analysis_id,
                        event=verification_failed.event,
                        status=verification_failed.status,
                        message=verification_failed.message,
                        sequence=verification_failed.sequence,
                        agent=verification_failed.agent,
                        claim_id=verification_failed.claim_id,
                        timestamp=verification_failed.timestamp,
                    )
                )
                sequence += 1
                await session.execute(
                    update(ClaimRecord)
                    .where(
                        ClaimRecord.analysis_id == analysis.id,
                        ClaimRecord.status.is_(None),
                        ClaimRecord.verification_error.is_(None),
                    )
                    .values(
                        verification_error=(
                            "Verification was interrupted by an application restart."
                        )
                    )
                )
            event = create_progress_event(
                analysis_id=analysis.id,
                event="analysis_failed",
                status="failed",
                message="Analysis was interrupted by an application restart.",
                sequence=sequence,
                agent=(
                    "verification_agent"
                    if verification_started is not None
                    else None
                ),
            )
            analysis.status = "failed"
            await session.execute(
                update(ResearchTaskRecord)
                .where(
                    ResearchTaskRecord.analysis_id == analysis.id,
                    ResearchTaskRecord.status.in_(("queued", "running")),
                )
                .values(
                    status="research_failed",
                    error_message="The analysis was interrupted by an application restart.",
                    finished_at=event.timestamp,
                )
            )
            session.add(
                AnalysisEvent(
                    analysis_id=event.analysis_id,
                    event=event.event,
                    status=event.status,
                    message=event.message,
                    sequence=event.sequence,
                    timestamp=event.timestamp,
                    agent=event.agent,
                    claim_id=event.claim_id,
                )
            )


async def dispose_database() -> None:
    await engine.dispose()


def _ensure_integration_columns(sync_connection: Connection) -> None:
    additions = {
        "analysis_claims": {
            "status": "VARCHAR(24)",
            "confidence": "FLOAT",
            "verification_error": "TEXT",
        },
        "analysis_events": {
            "agent": "VARCHAR(32)",
            "claim_id": "VARCHAR(100)",
        },
        "consistency_findings": {
            "rule_id": "VARCHAR(80) NOT NULL DEFAULT 'legacy_consistency'",
            "is_red_flag": "BOOLEAN NOT NULL DEFAULT 0",
            "assessment_status": (
                "VARCHAR(32) NOT NULL DEFAULT 'possible_inconsistency'"
            ),
            "evidence_ids": "JSON NOT NULL DEFAULT '[]'",
            "slide_numbers": "JSON NOT NULL DEFAULT '[]'",
            "quoted_text": "JSON NOT NULL DEFAULT '[]'",
        },
    }
    inspector = inspect(sync_connection)
    for table_name, columns in additions.items():
        if not inspector.has_table(table_name):
            continue
        existing = {
            column["name"] for column in inspector.get_columns(table_name)
        }
        for column_name, column_type in columns.items():
            if column_name not in existing:
                sync_connection.execute(
                    text(
                        f"ALTER TABLE {table_name} "
                        f"ADD COLUMN {column_name} {column_type}"
                    )
                )
