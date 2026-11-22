from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy import func, select, update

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
        ResearchTaskRecord,
    )

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async with AsyncSessionLocal.begin() as session:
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
            event = create_progress_event(
                analysis_id=analysis.id,
                event="analysis_failed",
                status="failed",
                message="Analysis was interrupted by an application restart.",
                sequence=sequence,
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
                )
            )


async def dispose_database() -> None:
    await engine.dispose()
