import asyncio
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import event, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.core.config import Settings
from app.core.verification_config import VerificationConfig
from app.database.models import (
    AnalysisRun,
    Base,
    ClaimRecord,
    ResearchFindingRecord,
    ResearchSourceRecord,
    ResearchTaskRecord,
    VerificationResultRecord,
)
from app.schemas.verification import (
    CriticAssessment,
    CriticTrace,
    VerificationCheckTrace,
    VerificationResult,
)
from app.services.verification_persistence import (
    get_verification_result,
    persist_verification_result,
)


def test_verification_configuration_loads_from_existing_settings():
    settings = Settings(
        _env_file=None,
        verification={
            "numeric_tolerance": Decimal("0.12"),
            "critic_enabled": False,
        },
    )
    assert settings.verification.numeric_tolerance == Decimal("0.12")
    assert settings.verification.critic_enabled is False
    assert sum(
        (
            settings.verification.source_credibility_weight,
            settings.verification.relevance_weight,
            settings.verification.directness_weight,
            settings.verification.independent_agreement_weight,
            settings.verification.recency_weight,
        )
    ) == Decimal("1.00")


def test_verification_configuration_is_read_from_nested_environment(monkeypatch):
    monkeypatch.setenv("VERIFICATION__NUMERIC_TOLERANCE", "0.15")
    settings = Settings(_env_file=None)
    assert settings.verification.numeric_tolerance == Decimal("0.15")


def test_verification_configuration_rejects_zero_total_weights():
    with pytest.raises(ValueError, match="At least one verification confidence weight"):
        VerificationConfig(
            source_credibility_weight=0,
            relevance_weight=0,
            directness_weight=0,
            independent_agreement_weight=0,
            recency_weight=0,
        )


def test_verification_configuration_rejects_inverted_credibility_scores():
    with pytest.raises(ValueError, match="scores must be ordered"):
        VerificationConfig(
            high_credibility_score=0.5,
            medium_credibility_score=0.7,
        )


def _result_record(analysis_id, claim_id):
    return VerificationResultRecord(
        analysis_id=analysis_id,
        claim_id=claim_id,
        status="supported",
        confidence=0.8,
        rationale="Stored verifier rationale.",
        evidence_ids=["finding-1"],
        limitations=[],
        verdict_source="system",
        check_trace={"rules_fired": ["credible_support"]},
        verifier_output={"status": "supported"},
        critic_output=None,
    )


def test_verification_result_table_enforces_claim_foreign_key():
    async def run_test():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )

        @event.listens_for(engine.sync_engine, "connect")
        def enable_foreign_keys(dbapi_connection, _):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
            enabled = await connection.scalar(text("PRAGMA foreign_keys"))
            assert enabled == 1

        session_factory = async_sessionmaker(engine, expire_on_commit=False)
        async with session_factory.begin() as session:
            analysis = AnalysisRun(
                company_name="TestCo",
                filename="deck.pptx",
                stored_path="deck.pptx",
            )
            session.add(analysis)
            await session.flush()
            session.add(
                ClaimRecord(
                    analysis_id=analysis.id,
                    claim_id="claim-1",
                    claim_text="TestCo serves 100 customers.",
                    category="traction",
                    slide_number=1,
                    exact_quote="TestCo serves 100 customers.",
                )
            )
            await session.flush()
            session.add(_result_record(analysis.id, "claim-1"))
            await session.flush()

            stored = await session.scalar(
                select(VerificationResultRecord).where(
                    VerificationResultRecord.analysis_id == analysis.id,
                    VerificationResultRecord.claim_id == "claim-1",
                )
            )
            assert stored is not None
            assert stored.verifier_output == {"status": "supported"}

            session.add(_result_record(analysis.id, "unknown-claim"))
            with pytest.raises(IntegrityError):
                await session.flush()
            await session.rollback()

        await engine.dispose()

    asyncio.run(run_test())


def test_verification_result_persists_and_updates_auditable_outputs():
    async def run_test():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )

        @event.listens_for(engine.sync_engine, "connect")
        def enable_foreign_keys(dbapi_connection, _):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        session_factory = async_sessionmaker(engine, expire_on_commit=False)

        async with session_factory.begin() as session:
            analysis = AnalysisRun(
                company_name="TestCo",
                filename="deck.pptx",
                stored_path="deck.pptx",
            )
            session.add(analysis)
            await session.flush()
            session.add(
                ClaimRecord(
                    analysis_id=analysis.id,
                    claim_id="claim-1",
                    claim_text="TestCo raised $50 million.",
                    category="financial",
                    slide_number=1,
                    exact_quote="TestCo raised $50 million.",
                )
            )
            await session.flush()
            analysis_id = analysis.id
            task = ResearchTaskRecord(
                analysis_id=analysis_id,
                claim_id="claim-1",
                agent="financial",
                status="evidence_found",
                entity="TestCo",
                claim_type="factual",
                dedupe_key="verification-test-task",
            )
            source = ResearchSourceRecord(
                normalized_url="https://news.example.com/story",
                url="https://news.example.com/story",
                title="TestCo funding",
                source_type="news",
                retrieved_at=datetime(2024, 6, 2, tzinfo=timezone.utc),
                content_hash="a" * 64,
                credibility="high",
                credibility_reason="Established publication.",
                content="TestCo raised $20 million.",
            )
            session.add_all((task, source))
            await session.flush()
            session.add(
                ResearchFindingRecord(
                    finding_id="finding-1",
                    analysis_id=analysis_id,
                    claim_id="claim-1",
                    task_id=task.id,
                    source_id=source.id,
                    agent_name="financial",
                    finding_summary="Funding report.",
                    evidence_text="TestCo raised $20 million.",
                    stance="contradicts",
                    stance_rationale="The reported amount differs.",
                    source_title=source.title,
                    source_url=source.url,
                    source_type=source.source_type,
                    publication_date="2024-06-01",
                    retrieved_at=source.retrieved_at,
                    relevance=0.9,
                    credibility="high",
                    credibility_reason=source.credibility_reason,
                    research_status="evidence_found",
                )
            )
            await session.flush()

            first = VerificationResult(
                claim_id="claim-1",
                status="contradicted",
                confidence=0.82,
                rationale="Initial verifier result. The source conflicts.",
                evidence_ids=["finding-1"],
                verdict_source="system",
                check_trace=VerificationCheckTrace(
                    rules_fired=["credible_direct_contradiction"],
                    initial_verifier_output={
                        "status": "contradicted",
                        "confidence": 0.82,
                    },
                ),
            )
            await persist_verification_result(session, analysis_id, first)

        second = first.model_copy(
            update={
                "status": "needs_review",
                "confidence": 0.75,
                "rationale": "Review is needed. The critic found a concern.",
                "needs_human_review_reason": "The critic identified a credible concern.",
                "check_trace": first.check_trace.model_copy(
                    update={
                        "rules_fired": [
                            "credible_direct_contradiction",
                            "critic_downgrade",
                        ],
                        "critic_output": CriticTrace(
                            status="completed",
                            assessment=CriticAssessment(
                                credible_reason_exists=True,
                                reason="The source is dated.",
                                evidence_ids=["finding-1"],
                            ),
                        ),
                    }
                ),
            }
        )
        async with session_factory.begin() as session:
            updated = await persist_verification_result(
                session,
                analysis_id,
                second,
            )
            assert updated.status == "needs_review"
            assert updated.verifier_output["status"] == "contradicted"
            assert updated.critic_output["status"] == "completed"

        async with session_factory() as session:
            loaded = await get_verification_result(
                session,
                analysis_id,
                "claim-1",
            )
            assert loaded is not None
            assert loaded.status == "needs_review"
            assert loaded.check_trace.critic_output.status == "completed"
            assert loaded.check_trace.initial_verifier_output["status"] == "contradicted"
            assert await get_verification_result(
                session,
                analysis_id,
                "unknown-claim",
            ) is None

        invalid = second.model_copy(update={"evidence_ids": ["unknown-finding"]})
        with pytest.raises(ValueError, match="findings not stored"):
            async with session_factory.begin() as session:
                await persist_verification_result(session, analysis_id, invalid)

        async with session_factory.begin() as session:
            with pytest.raises(ValueError, match="does not belong to analysis"):
                invalid = second.model_copy(
                    update={"claim_id": "unknown-claim"}
                )
                await persist_verification_result(session, analysis_id, invalid)
        await engine.dispose()

    asyncio.run(run_test())
