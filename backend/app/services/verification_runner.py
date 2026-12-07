import asyncio
import logging
from collections import Counter, defaultdict
from collections.abc import Awaitable, Callable, Sequence

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.database import connection
from app.database.models import (
    AnalysisRun,
    ClaimRecord,
    ResearchFindingRecord,
    ResearchSourceRecord,
    ResearchTaskRecord,
    VerificationResultRecord,
)
from app.graph.events import (
    ProgressEvent,
    ProgressEventName,
    ProgressStatus,
    create_progress_event,
)
from app.schemas.research import TERMINAL_RESEARCH_TASK_STATUSES
from app.schemas.verification import (
    VerificationClaim,
    VerificationResult,
    VerificationSummary,
    VerificationStatus,
    StoredFinding,
)
from app.services.model_router import ModelRouter
from app.services.verification import verify_claim
from app.services.verification_persistence import persist_verification_result

logger = logging.getLogger(__name__)
_CLAIM_VERIFICATION_ERROR = "Verification could not be completed for this claim."

ProgressCallback = Callable[[ProgressEvent], Awaitable[None]]


class VerificationCoordinator:
    def __init__(
        self,
        *,
        settings: Settings | None = None,
        model_router: ModelRouter | None = None,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.model_router = model_router or ModelRouter(settings=self.settings)
        self.session_factory = session_factory or connection.AsyncSessionLocal

    async def run(
        self,
        analysis_id: str,
        *,
        prior_events: Sequence[ProgressEvent] = (),
        event_callback: ProgressCallback | None = None,
    ) -> tuple[VerificationSummary, list[ProgressEvent]]:
        await self._reset_results(analysis_id)
        claims, tasks, findings_by_claim = await self._load_stored_evidence(analysis_id)
        task_by_claim = self._terminal_task_map(claims, tasks)

        emitted: list[ProgressEvent] = []
        sequence = max((event.sequence for event in prior_events), default=0)
        sequence_lock = asyncio.Lock()

        async def emit(
            name: ProgressEventName,
            status: ProgressStatus,
            message: str,
            claim_id: str | None = None,
        ) -> None:
            nonlocal sequence
            async with sequence_lock:
                sequence += 1
                event = create_progress_event(
                    analysis_id=analysis_id,
                    event=name,
                    status=status,
                    message=message,
                    sequence=sequence,
                    agent="verification_agent",
                    claim_id=claim_id,
                )
                emitted.append(event)
                if event_callback is not None:
                    await event_callback(event)

        await emit(
            "verification_agent_started",
            "running",
            "Verification Agent started using stored research evidence.",
        )
        total = len(claims)
        if total == 0:
            summary = VerificationSummary(
                status="skipped",
                total_claims=0,
                verified=0,
                failed=0,
                pending=0,
                skipped=0,
                by_status={},
            )
            await emit(
                "verification_agent_completed",
                "completed",
                "No claims were available for verification.",
            )
            return summary, emitted

        semaphore = asyncio.Semaphore(max(1, self.settings.research_max_concurrency))
        statuses: list[VerificationStatus | None] = [None] * total
        failures = 0

        async def verify_one(index: int, claim_row: ClaimRecord) -> None:
            nonlocal failures
            task = task_by_claim[claim_row.claim_id]
            async with semaphore:
                await emit(
                    "claim_verification_started",
                    "running",
                    f"Verifying claim {index + 1} of {total}.",
                    claim_row.claim_id,
                )
                claim = VerificationClaim(
                    claim_id=claim_row.claim_id,
                    claim_text=claim_row.claim_text,
                    category=claim_row.category,
                    claim_type=task.claim_type,
                    entity=task.entity,
                    slide_number=claim_row.slide_number,
                )
                stored_findings = (
                    findings_by_claim.get(claim_row.claim_id, [])
                    if task.status == "evidence_found"
                    else []
                )

                async def verify_and_persist() -> VerificationResult:
                    result = await verify_claim(
                        claim,
                        stored_findings,
                        task.status,
                        model_router=self.model_router,
                        config=self.settings.verification,
                    )
                    async with self.session_factory.begin() as session:
                        await persist_verification_result(
                            session,
                            analysis_id,
                            result,
                        )
                        await session.execute(
                            update(ClaimRecord)
                            .where(
                                ClaimRecord.analysis_id == analysis_id,
                                ClaimRecord.claim_id == claim_row.claim_id,
                            )
                            .values(
                                status=result.status,
                                confidence=result.confidence,
                                verification_error=None,
                            )
                        )
                    return result

                try:
                    result = await asyncio.wait_for(
                        verify_and_persist(),
                        timeout=max(1, self.settings.research_task_timeout_seconds),
                    )
                    statuses[index] = result.status
                    completion_status: ProgressStatus = "completed"
                    completion_message = (
                        f"Claim {index + 1} of {total} verification completed."
                    )
                except Exception as exc:
                    failures += 1
                    logger.error(
                        "Verification failed for claim %s (%s)",
                        claim_row.claim_id,
                        type(exc).__name__,
                    )
                    async with self.session_factory.begin() as session:
                        await session.execute(
                            delete(VerificationResultRecord).where(
                                VerificationResultRecord.analysis_id == analysis_id,
                                VerificationResultRecord.claim_id == claim_row.claim_id,
                            )
                        )
                        await session.execute(
                            update(ClaimRecord)
                            .where(
                                ClaimRecord.analysis_id == analysis_id,
                                ClaimRecord.claim_id == claim_row.claim_id,
                            )
                            .values(
                                status=None,
                                confidence=None,
                                verification_error=_CLAIM_VERIFICATION_ERROR,
                            )
                        )
                    completion_status = "failed"
                    completion_message = (
                        f"Claim {index + 1} of {total} could not be verified."
                    )
                await emit(
                    "claim_verification_completed",
                    completion_status,
                    completion_message,
                    claim_row.claim_id,
                )

        outcomes = await asyncio.gather(
            *(
                verify_one(index, claim_row)
                for index, claim_row in enumerate(claims)
            ),
            return_exceptions=True,
        )
        infrastructure_errors = [
            outcome for outcome in outcomes if isinstance(outcome, BaseException)
        ]
        if infrastructure_errors:
            raise RuntimeError("The verification run could not persist its results.")

        verified = total - failures
        by_status = Counter(status for status in statuses if status is not None)
        if failures == total:
            run_status = "failed"
            event_name: ProgressEventName = "verification_agent_failed"
            event_status: ProgressStatus = "failed"
            message = f"Verification failed for all {total} claims."
        elif failures:
            run_status = "partial"
            event_name = "verification_agent_completed"
            event_status = "completed"
            message = (
                f"Verification completed for {verified} of {total} claims; "
                f"{failures} failed."
            )
        else:
            run_status = "completed"
            event_name = "verification_agent_completed"
            event_status = "completed"
            message = f"Verification completed for all {total} claims."
        summary = VerificationSummary(
            status=run_status,
            total_claims=total,
            verified=verified,
            failed=failures,
            pending=0,
            skipped=0,
            by_status={
                status: by_status.get(status, 0)
                for status in (
                    "supported",
                    "contradicted",
                    "unverifiable",
                    "needs_review",
                )
            },
        )
        await emit(event_name, event_status, message)
        return summary, emitted

    async def _reset_results(self, analysis_id: str) -> None:
        async with self.session_factory.begin() as session:
            await session.execute(
                delete(VerificationResultRecord).where(
                    VerificationResultRecord.analysis_id == analysis_id
                )
            )
            await session.execute(
                update(ClaimRecord)
                .where(ClaimRecord.analysis_id == analysis_id)
                .values(status=None, confidence=None, verification_error=None)
            )

    async def _load_stored_evidence(
        self,
        analysis_id: str,
    ) -> tuple[
        list[ClaimRecord],
        list[ResearchTaskRecord],
        dict[str, list[StoredFinding]],
    ]:
        async with self.session_factory() as session:
            analysis = await session.get(AnalysisRun, analysis_id)
            if analysis is None:
                raise RuntimeError("The analysis record is unavailable for verification.")
            claims = list(
                await session.scalars(
                    select(ClaimRecord)
                    .where(ClaimRecord.analysis_id == analysis_id)
                    .order_by(ClaimRecord.slide_number, ClaimRecord.claim_id)
                )
            )
            tasks = list(
                await session.scalars(
                    select(ResearchTaskRecord)
                    .where(ResearchTaskRecord.analysis_id == analysis_id)
                    .order_by(ResearchTaskRecord.claim_id)
                )
            )
            rows = (
                await session.execute(
                    select(ResearchFindingRecord, ResearchSourceRecord.content)
                    .join(
                        ResearchSourceRecord,
                        ResearchFindingRecord.source_id == ResearchSourceRecord.id,
                    )
                    .where(ResearchFindingRecord.analysis_id == analysis_id)
                )
            ).all()

        findings_by_claim: dict[str, list[StoredFinding]] = defaultdict(list)
        for finding, source_content in rows:
            findings_by_claim[finding.claim_id].append(
                StoredFinding(
                    finding_id=finding.finding_id,
                    claim_id=finding.claim_id,
                    source_id=finding.source_id,
                    source_url=finding.source_url,
                    source_title=finding.source_title,
                    source_type=finding.source_type,
                    publication_date=finding.publication_date,
                    retrieved_at=finding.retrieved_at,
                    credibility=finding.credibility,
                    relevance=finding.relevance,
                    stance=finding.stance,
                    evidence_text=finding.evidence_text,
                    source_content=source_content,
                    limitations=finding.limitations,
                    research_status=finding.research_status,
                )
            )
        return claims, tasks, findings_by_claim

    @staticmethod
    def _terminal_task_map(
        claims: list[ClaimRecord],
        tasks: list[ResearchTaskRecord],
    ) -> dict[str, ResearchTaskRecord]:
        tasks_by_claim: dict[str, list[ResearchTaskRecord]] = defaultdict(list)
        for task in tasks:
            if task.status not in TERMINAL_RESEARCH_TASK_STATUSES:
                raise RuntimeError(
                    "Verification requires every research task to be terminal."
                )
            tasks_by_claim[task.claim_id].append(task)
        if any(len(tasks_by_claim.get(claim.claim_id, [])) != 1 for claim in claims):
            raise RuntimeError(
                "Verification requires exactly one terminal research task per claim."
            )
        return {
            claim_id: claim_tasks[0]
            for claim_id, claim_tasks in tasks_by_claim.items()
        }
