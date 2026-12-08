from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import (
    ClaimRecord,
    ConsistencyFindingRecord,
    ConsistencyRunRecord,
    ResearchFindingRecord,
    ResearchSourceRecord,
    VerificationResultRecord,
)
from app.schemas.consistency import ConsistencyFinding


async def persist_consistency_finding(
    session: AsyncSession,
    run: ConsistencyRunRecord,
    finding: ConsistencyFinding,
) -> ConsistencyFindingRecord:
    """Validate all evidence ownership before storing a consistency finding."""
    claim_ids = set(finding.related_claim_ids)
    if not claim_ids or finding.finding_id == "":
        raise ValueError("Consistency findings require an ID and related claims.")

    claims = list(
        await session.scalars(
            select(ClaimRecord).where(
                ClaimRecord.analysis_id == run.analysis_id,
                ClaimRecord.claim_id.in_(claim_ids),
            )
        )
    )
    claim_by_id = {claim.claim_id: claim for claim in claims}
    if set(claim_by_id) != claim_ids:
        raise ValueError("Consistency finding references claims outside this analysis.")
    if not set(finding.evidence_ids).issubset(set(finding.supporting_finding_ids)):
        raise ValueError("Evidence IDs must be stored supporting finding IDs.")

    verification_ids = set(finding.related_verification_result_ids)
    if verification_ids:
        results = list(
            await session.scalars(
                select(VerificationResultRecord).where(
                    VerificationResultRecord.analysis_id == run.analysis_id,
                    VerificationResultRecord.id.in_(verification_ids),
                    VerificationResultRecord.claim_id.in_(claim_ids),
                )
            )
        )
        if {result.id for result in results} != verification_ids:
            raise ValueError(
                "Consistency finding references verification results outside this analysis."
            )

    finding_ids = set(finding.supporting_finding_ids)
    stored_findings: dict[str, ResearchFindingRecord] = {}
    if finding_ids:
        stored = list(
            await session.scalars(
                select(ResearchFindingRecord).where(
                    ResearchFindingRecord.analysis_id == run.analysis_id,
                    ResearchFindingRecord.finding_id.in_(finding_ids),
                    ResearchFindingRecord.claim_id.in_(claim_ids),
                )
            )
        )
        stored_findings = {item.finding_id: item for item in stored}
        if set(stored_findings) != finding_ids:
            raise ValueError(
                "Consistency finding references evidence outside this analysis."
            )

    reference_finding_ids: set[str] = set()
    for reference in finding.evidence_references:
        if reference.claim_id not in claim_by_id:
            raise ValueError("Evidence reference points to an unknown claim.")
        if reference.kind == "pitch_deck_claim":
            claim = claim_by_id[reference.claim_id]
            if (
                reference.excerpt != claim.exact_quote
                or reference.slide_number != claim.slide_number
            ):
                raise ValueError("Pitch-deck evidence does not match stored claim text.")
            continue

        if (
            reference.finding_id is None
            or reference.source_id is None
            or reference.source_url is None
        ):
            raise ValueError("Research references require stored evidence identifiers.")
        record = stored_findings.get(reference.finding_id)
        if record is None or record.claim_id != reference.claim_id:
            raise ValueError("Evidence reference points to an unknown stored finding.")
        if record.source_id != reference.source_id or record.evidence_text != reference.excerpt:
            raise ValueError("Evidence reference does not match the stored finding.")
        reference_finding_ids.add(record.finding_id)
        source = await session.scalar(
            select(ResearchSourceRecord).where(
                ResearchSourceRecord.id == record.source_id,
                ResearchSourceRecord.url == reference.source_url,
            )
        )
        if source is None:
            raise ValueError("Evidence reference source does not belong to this finding.")

    if not finding_ids.issubset(reference_finding_ids):
        raise ValueError("Every supporting finding must have an evidence reference.")
    deck_references = [
        reference
        for reference in finding.evidence_references
        if reference.kind == "pitch_deck_claim"
    ]
    if set(finding.slide_numbers) != {
        reference.slide_number
        for reference in deck_references
        if reference.slide_number is not None
    }:
        raise ValueError("Slide numbers must match stored pitch-deck references.")
    if set(finding.quoted_text) != {reference.excerpt for reference in deck_references}:
        raise ValueError("Quoted text must match stored pitch-deck references.")

    record = ConsistencyFindingRecord(
        finding_id=finding.finding_id,
        rule_id=finding.rule_id,
        is_red_flag=finding.is_red_flag,
        run_id=run.id,
        analysis_id=run.analysis_id,
        claim_id=finding.related_claim_ids[0],
        kind=finding.kind,
        assessment_status=finding.assessment_status,
        category=finding.category,
        severity=finding.severity,
        title=finding.title,
        description=finding.description,
        related_claim_ids=finding.related_claim_ids,
        related_verification_result_ids=finding.related_verification_result_ids,
        supporting_finding_ids=finding.supporting_finding_ids,
        evidence_ids=finding.evidence_ids,
        slide_numbers=finding.slide_numbers,
        quoted_text=finding.quoted_text,
        evidence_references=[
            reference.model_dump(mode="json")
            for reference in finding.evidence_references
        ],
        why_it_matters=finding.why_it_matters,
        confidence=finding.confidence,
        recommended_human_review_action=finding.recommended_human_review_action,
    )
    session.add(record)
    await session.flush()
    return record
