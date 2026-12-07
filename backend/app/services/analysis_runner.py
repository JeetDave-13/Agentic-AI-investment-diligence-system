import logging

from sqlalchemy import delete, func, select, update

from app.database import connection
from app.database.models import (
    AnalysisEvent,
    AnalysisRun,
    ClaimRecord,
    ResearchTaskRecord,
)
from app.graph.events import ProgressEvent, create_progress_event
from app.graph.workflow import run_analysis
from app.services.event_broker import event_broker
from app.services.verification_runner import VerificationCoordinator
from app.services.consistency_runner import ConsistencyCoordinator
from app.schemas.claims import ClaimsExtractionResult, ExtractedClaim
from app.services.research_runner import ResearchCoordinator

logger = logging.getLogger(__name__)
_TERMINAL_EVENTS = {"done", "analysis_failed"}


def _event_record(event: ProgressEvent) -> AnalysisEvent:
    return AnalysisEvent(
        analysis_id=event.analysis_id,
        event=event.event,
        status=event.status,
        message=event.message,
        sequence=event.sequence,
        timestamp=event.timestamp,
        agent=event.agent,
        claim_id=event.claim_id,
    )


async def execute_analysis(analysis_id: str, document_path: str) -> None:
    terminal_event: ProgressEvent | None = None
    last_sequence = 0

    async def persist_claims_for_research(
        claims: ClaimsExtractionResult,
    ) -> None:
        async with connection.AsyncSessionLocal.begin() as session:
            await session.execute(
                delete(ClaimRecord).where(ClaimRecord.analysis_id == analysis_id)
            )
            session.add_all(
                [
                    ClaimRecord(
                        analysis_id=analysis_id,
                        claim_id=claim.claim_id,
                        claim_text=claim.claim_text,
                        category=claim.category,
                        slide_number=claim.slide_number,
                        exact_quote=claim.exact_quote,
                        context=claim.context,
                    )
                    for claim in claims.claims
                ]
            )

    async def publish_progress(event: ProgressEvent) -> None:
        nonlocal terminal_event, last_sequence
        last_sequence = max(last_sequence, event.sequence)
        if event.event in _TERMINAL_EVENTS:
            terminal_event = event
            return

        async with connection.AsyncSessionLocal.begin() as session:
            analysis = await session.get(AnalysisRun, analysis_id)
            if analysis is None:
                raise RuntimeError("Analysis record disappeared during execution.")
            session.add(_event_record(event))
        await event_broker.publish(event)

    try:
        async with connection.AsyncSessionLocal.begin() as session:
            analysis = await session.get(AnalysisRun, analysis_id)
            if analysis is None:
                logger.error("Analysis %s disappeared before execution", analysis_id)
                return
            analysis.status = "running"

        state = await run_analysis(
            analysis_id,
            document_path,
            event_callback=publish_progress,
            claims_ready_callback=persist_claims_for_research,
        )
        if terminal_event is None:
            terminal_event = next(
                (
                    event
                    for event in state.get("progress_events", [])
                    if event.event in _TERMINAL_EVENTS
                ),
                None,
            )
        if terminal_event is None:
            raise RuntimeError("Analysis workflow did not produce a terminal event.")

        async with connection.AsyncSessionLocal.begin() as session:
            analysis = await session.get(AnalysisRun, analysis_id)
            if analysis is None:
                raise RuntimeError("Analysis record disappeared during execution.")

            claims = state.get("claims")
            if claims is not None:
                analysis.claim_count = claims.total_claims
            else:
                analysis.claim_count = None
            analysis.status = state["status"]
            session.add(_event_record(terminal_event))

    except Exception:
        logger.exception("Analysis %s could not be completed", analysis_id)
        terminal_event = create_progress_event(
            analysis_id=analysis_id,
            event="analysis_failed",
            status="failed",
            message="Analysis could not be completed.",
            sequence=last_sequence + 1,
        )
        try:
            async with connection.AsyncSessionLocal.begin() as session:
                analysis = await session.get(AnalysisRun, analysis_id)
                if analysis is not None:
                    highest_sequence = (
                        await session.scalar(
                            select(func.max(AnalysisEvent.sequence)).where(
                                AnalysisEvent.analysis_id == analysis_id
                            )
                        )
                        or 0
                    )
                    terminal_event = terminal_event.model_copy(
                        update={"sequence": max(last_sequence, highest_sequence) + 1}
                    )
                    analysis.status = "failed"
                    analysis.claim_count = None
                    await session.execute(
                        update(ResearchTaskRecord)
                        .where(
                            ResearchTaskRecord.analysis_id == analysis_id,
                            ResearchTaskRecord.status.in_(("queued", "running")),
                        )
                        .values(
                            status="research_failed",
                            error_message="The analysis could not be completed.",
                            finished_at=terminal_event.timestamp,
                        )
                    )
                    await session.execute(
                        delete(ClaimRecord).where(
                            ClaimRecord.analysis_id == analysis_id
                        )
                    )
                    session.add(_event_record(terminal_event))
        except Exception:
            logger.exception(
                "Could not persist failure status for analysis %s", analysis_id
            )

    if terminal_event is not None:
        await event_broker.publish(terminal_event)


async def execute_research_rerun(analysis_id: str) -> None:
    """Rerun research for stored claims, then verify the refreshed evidence."""
    async with connection.AsyncSessionLocal() as session:
        analysis = await session.get(AnalysisRun, analysis_id)
        if analysis is None:
            return
        claim_rows = list(
            await session.scalars(
                select(ClaimRecord)
                .where(ClaimRecord.analysis_id == analysis_id)
                .order_by(ClaimRecord.claim_id)
            )
        )

    claims = ClaimsExtractionResult(
        document_name=analysis.filename,
        total_claims=len(claim_rows),
        claims=[
            ExtractedClaim.model_construct(
                claim_id=row.claim_id,
                claim_text=row.claim_text,
                category=row.category,
                slide_number=row.slide_number,
                exact_quote=row.exact_quote,
                context=row.context,
            )
            for row in claim_rows
        ],
    )
    last_sequence = 0
    progress_events: list[ProgressEvent] = []
    verification_started = False

    async def publish_progress(event: ProgressEvent) -> None:
        nonlocal last_sequence
        last_sequence = max(last_sequence, event.sequence)
        progress_events.append(event)
        async with connection.AsyncSessionLocal.begin() as session:
            session.add(_event_record(event))
        await event_broker.publish(event)

    try:
        await ResearchCoordinator().run(
            analysis_id,
            claims,
            event_callback=publish_progress,
        )
        verification_started = True
        verification_summary, _verification_events = await VerificationCoordinator().run(
            analysis_id,
            prior_events=progress_events,
            event_callback=publish_progress,
        )
        await ConsistencyCoordinator().run(
            analysis_id,
            verification_summary,
            prior_events=progress_events,
            event_callback=publish_progress,
        )
        done = create_progress_event(
            analysis_id=analysis_id,
            event="done",
            status="completed",
            message="Research and verification rerun completed.",
            sequence=last_sequence + 1,
        )
        async with connection.AsyncSessionLocal.begin() as session:
            analysis = await session.get(AnalysisRun, analysis_id)
            if analysis is None:
                raise RuntimeError("Analysis record disappeared during research rerun.")
            analysis.status = "completed"
            session.add(_event_record(done))
        await event_broker.publish(done)
    except Exception as exc:
        logger.error(
            "Research rerun %s could not be completed (%s)",
            analysis_id,
            type(exc).__name__,
        )
        verification_failure: ProgressEvent | None = None
        failed = create_progress_event(
            analysis_id=analysis_id,
            event="analysis_failed",
            status="failed",
            message="Research rerun could not be completed.",
            sequence=last_sequence + 1,
            agent="verification_agent" if verification_started else None,
        )
        async with connection.AsyncSessionLocal.begin() as session:
            analysis = await session.get(AnalysisRun, analysis_id)
            if analysis is not None:
                highest_sequence = (
                    await session.scalar(
                        select(func.max(AnalysisEvent.sequence)).where(
                            AnalysisEvent.analysis_id == analysis_id
                        )
                    )
                    or 0
                )
                if verification_started:
                    verification_failure = create_progress_event(
                        analysis_id=analysis_id,
                        event="verification_agent_failed",
                        status="failed",
                        message="Verification could not be completed.",
                        sequence=max(last_sequence, highest_sequence) + 1,
                        agent="verification_agent",
                    )
                    failed = failed.model_copy(
                        update={"sequence": verification_failure.sequence + 1}
                    )
                    session.add(_event_record(verification_failure))
                else:
                    failed = failed.model_copy(
                        update={"sequence": max(last_sequence, highest_sequence) + 1}
                    )
                analysis.status = "failed"
            session.add(_event_record(failed))
        if verification_failure is not None:
            await event_broker.publish(verification_failure)
        await event_broker.publish(failed)


async def execute_verification(analysis_id: str) -> None:
    """Run verification only, against the research evidence already in storage."""
    terminal_event: ProgressEvent | None = None
    last_sequence = 0
    progress_events: list[ProgressEvent] = []

    async def publish_progress(event: ProgressEvent) -> None:
        nonlocal terminal_event, last_sequence
        last_sequence = max(last_sequence, event.sequence)
        progress_events.append(event)
        if event.event in _TERMINAL_EVENTS:
            terminal_event = event
            return
        async with connection.AsyncSessionLocal.begin() as session:
            session.add(_event_record(event))
        await event_broker.publish(event)

    try:
        verification_summary, emitted = await VerificationCoordinator().run(
            analysis_id,
            event_callback=publish_progress,
        )
        await ConsistencyCoordinator().run(
            analysis_id,
            verification_summary,
            prior_events=progress_events or emitted,
            event_callback=publish_progress,
        )
        if terminal_event is None:
            terminal_event = create_progress_event(
                analysis_id=analysis_id,
                event="done",
                status="completed",
                message="Verification run completed.",
                sequence=max(
                    last_sequence,
                    max((event.sequence for event in emitted), default=0),
                )
                + 1,
            )
        async with connection.AsyncSessionLocal.begin() as session:
            analysis = await session.get(AnalysisRun, analysis_id)
            if analysis is None:
                raise RuntimeError("Analysis record disappeared during verification.")
            analysis.status = "completed"
            session.add(_event_record(terminal_event))
    except Exception as exc:
        logger.error(
            "Verification run %s could not be completed (%s)",
            analysis_id,
            type(exc).__name__,
        )
        highest_sequence = last_sequence
        try:
            async with connection.AsyncSessionLocal.begin() as session:
                analysis = await session.get(AnalysisRun, analysis_id)
                if analysis is not None:
                    highest_sequence = max(
                        highest_sequence,
                        await session.scalar(
                            select(func.max(AnalysisEvent.sequence)).where(
                                AnalysisEvent.analysis_id == analysis_id
                            )
                        )
                        or 0,
                    )
                    agent_failed = create_progress_event(
                        analysis_id=analysis_id,
                        event="verification_agent_failed",
                        status="failed",
                        message="Verification could not be completed.",
                        sequence=highest_sequence + 1,
                        agent="verification_agent",
                    )
                    terminal_event = create_progress_event(
                        analysis_id=analysis_id,
                        event="analysis_failed",
                        status="failed",
                        message="Verification could not be completed.",
                        sequence=highest_sequence + 2,
                        agent="verification_agent",
                    )
                    analysis.status = "failed"
                    await session.execute(
                        update(ClaimRecord)
                        .where(
                            ClaimRecord.analysis_id == analysis_id,
                            ClaimRecord.status.is_(None),
                            ClaimRecord.verification_error.is_(None),
                        )
                        .values(
                            verification_error=(
                                "Verification run could not be completed."
                            )
                        )
                    )
                    session.add(_event_record(agent_failed))
                    session.add(_event_record(terminal_event))
        except Exception as persistence_error:
            logger.error(
                "Could not persist verification failure for analysis %s (%s)",
                analysis_id,
                type(persistence_error).__name__,
            )

    if terminal_event is not None:
        await event_broker.publish(terminal_event)
