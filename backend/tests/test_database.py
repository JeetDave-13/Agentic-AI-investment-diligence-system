import asyncio
from sqlalchemy import inspect
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.database.models import AnalysisRun, Base, PitchDocument


async def _test_database_initialization_and_relationship(tmp_path):
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{tmp_path / 'test.db'}",
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
        tables = await connection.run_sync(
            lambda sync_connection: inspect(sync_connection).get_table_names()
        )

    assert {"analyses", "pitch_documents"} <= set(tables)
    assert {"analyses", "pitch_documents"} <= set(Base.metadata.tables)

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
