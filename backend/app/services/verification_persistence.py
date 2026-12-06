from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import (
    ClaimRecord,
    ResearchFindingRecord,
    VerificationResultRecord,
)
from app.schemas.verification import VerificationResult


async def persist_verification_result(
    session: AsyncSession,
    analysis_id: str,
    result: VerificationResult,
) -> VerificationResultRecord:
    """Insert or replace the auditable result for an existing analysis claim."""
    claim = await session.scalar(
        select(ClaimRecord).where(
            ClaimRecord.analysis_id == analysis_id,
            ClaimRecord.claim_id == result.claim_id,
        )
    )
    if claim is None:
        raise ValueError(
            f"Claim {result.claim_id!r} does not belong to analysis {analysis_id!r}."
        )

    stored_findings = await session.execute(
        select(
            ResearchFindingRecord.finding_id,
            ResearchFindingRecord.source_id,
        ).where(
            ResearchFindingRecord.analysis_id == analysis_id,
            ResearchFindingRecord.claim_id == result.claim_id,
        )
    )
    finding_sources = dict(stored_findings.all())
    referenced_ids = set(result.evidence_ids)
    referenced_ids.update(
        evaluation.finding_id
        for evaluation in result.check_trace.finding_evaluations
    )
    referenced_ids.update(
        comparison.finding_id
        for comparison in result.check_trace.numeric_comparisons
    )
    initial_output = result.check_trace.initial_verifier_output
    if initial_output is not None:
        initial_ids = initial_output.get("evidence_ids", [])
        if not isinstance(initial_ids, list) or not all(
            isinstance(finding_id, str) for finding_id in initial_ids
        ):
            raise ValueError("Initial verifier evidence_ids must be a list of strings.")
        referenced_ids.update(initial_ids)
    if result.check_trace.critic_output is not None:
        assessment = result.check_trace.critic_output.assessment
        if assessment is not None:
            referenced_ids.update(assessment.evidence_ids)
    unknown_ids = referenced_ids - set(finding_sources)
    if unknown_ids:
        raise ValueError(
            "Verification result references findings not stored for this "
            f"analysis and claim: {', '.join(sorted(unknown_ids))}."
        )
    for evaluation in result.check_trace.finding_evaluations:
        if finding_sources[evaluation.finding_id] != evaluation.source_id:
            raise ValueError(
                f"Finding {evaluation.finding_id!r} has a different stored source id."
            )

    record = await session.scalar(
        select(VerificationResultRecord).where(
            VerificationResultRecord.analysis_id == analysis_id,
            VerificationResultRecord.claim_id == result.claim_id,
        )
    )
    if record is None:
        record = VerificationResultRecord(
            analysis_id=analysis_id,
            claim_id=result.claim_id,
            status=result.status,
            confidence=result.confidence,
            rationale=result.rationale,
            evidence_ids=result.evidence_ids,
            limitations=result.limitations,
            verdict_source=result.verdict_source,
            needs_human_review_reason=result.needs_human_review_reason,
            check_trace=result.check_trace.model_dump(mode="json"),
            verifier_output=result.check_trace.initial_verifier_output
            or result.model_dump(mode="json", exclude={"check_trace"}),
            critic_output=(
                result.check_trace.critic_output.model_dump(mode="json")
                if result.check_trace.critic_output is not None
                else None
            ),
        )
        session.add(record)
    else:
        record.status = result.status
        record.confidence = result.confidence
        record.rationale = result.rationale
        record.evidence_ids = result.evidence_ids
        record.limitations = result.limitations
        record.verdict_source = result.verdict_source
        record.needs_human_review_reason = result.needs_human_review_reason
        record.check_trace = result.check_trace.model_dump(mode="json")
        record.verifier_output = (
            result.check_trace.initial_verifier_output
            or result.model_dump(mode="json", exclude={"check_trace"})
        )
        record.critic_output = (
            result.check_trace.critic_output.model_dump(mode="json")
            if result.check_trace.critic_output is not None
            else None
        )
    await session.flush()
    return record


async def get_verification_result(
    session: AsyncSession,
    analysis_id: str,
    claim_id: str,
) -> VerificationResult | None:
    record = await session.scalar(
        select(VerificationResultRecord).where(
            VerificationResultRecord.analysis_id == analysis_id,
            VerificationResultRecord.claim_id == claim_id,
        )
    )
    if record is None:
        return None
    return VerificationResult(
        claim_id=record.claim_id,
        status=record.status,
        confidence=record.confidence,
        rationale=record.rationale,
        evidence_ids=record.evidence_ids,
        limitations=record.limitations,
        verdict_source=record.verdict_source,
        needs_human_review_reason=record.needs_human_review_reason,
        check_trace=record.check_trace,
    )
