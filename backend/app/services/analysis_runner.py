import logging

from sqlalchemy import delete

from app.database import connection
from app.database.models import AnalysisRun, ClaimRecord
from app.graph.events import ProgressEvent, create_progress_event
from app.graph.workflow import run_analysis
from app.services.event_broker import event_broker

logger = logging.getLogger(__name__)


async def execute_analysis(analysis_id: str, document_path: str) -> None:
    terminal_event: ProgressEvent | None = None
    last_sequence = 0

    async def publish_progress(event: ProgressEvent) -> None:
        nonlocal terminal_event, last_sequence
        last_sequence = max(last_sequence, event.sequence)
        if event.event in {"analysis_completed", "analysis_failed"}:
            terminal_event = event
            return
        await event_broker.publish(event)

    try:
        async with connection.AsyncSessionLocal() as session:
            analysis = await session.get(AnalysisRun, analysis_id)
            if analysis is None:
                logger.error("Analysis %s disappeared before execution", analysis_id)
                return
            analysis.status = "running"
            await session.commit()

        state = await run_analysis(
            analysis_id,
            document_path,
            event_callback=publish_progress,
        )

        async with connection.AsyncSessionLocal() as session:
            analysis = await session.get(AnalysisRun, analysis_id)
            if analysis is None:
                raise RuntimeError("Analysis record disappeared during execution.")

            claims = state.get("claims")
            await session.execute(
                delete(ClaimRecord).where(ClaimRecord.analysis_id == analysis_id)
            )
            if claims is not None:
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
                analysis.claim_count = claims.total_claims
            else:
                analysis.claim_count = None
            analysis.status = state["status"]
            await session.commit()

    except Exception:
        logger.exception("Analysis %s could not be completed", analysis_id)
        try:
            async with connection.AsyncSessionLocal() as session:
                analysis = await session.get(AnalysisRun, analysis_id)
                if analysis is not None:
                    analysis.status = "failed"
                    await session.commit()
        except Exception:
            logger.exception("Could not persist failure status for analysis %s", analysis_id)

        terminal_event = create_progress_event(
            analysis_id=analysis_id,
            event="analysis_failed",
            status="failed",
            message="Analysis could not be completed.",
            sequence=last_sequence + 1,
        )

    if terminal_event is not None:
        await event_broker.publish(terminal_event)
