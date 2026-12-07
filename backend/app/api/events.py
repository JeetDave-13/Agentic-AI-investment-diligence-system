import asyncio
import json
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.connection import get_session
from app.database.models import AnalysisEvent, AnalysisRun
from app.graph.events import ProgressEvent
from app.services.event_broker import EventBroker, EventSubscription, event_broker

router = APIRouter(tags=["events"])
_HEARTBEAT_SECONDS = 15
_TERMINAL_EVENTS = {"done", "analysis_failed"}


def _format_sse(event: ProgressEvent) -> str:
    data = json.dumps(event.model_dump(mode="json"), separators=(",", ":"))
    return f"id: {event.sequence}\nevent: {event.event}\ndata: {data}\n\n"


@router.get("/events/{analysis_id}")
async def stream_analysis_events(
    analysis_id: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
) -> StreamingResponse:
    analysis = await session.get(AnalysisRun, analysis_id)
    if analysis is None:
        raise HTTPException(status_code=404, detail="Analysis not found")

    after_sequence = 0
    if last_event_id is not None:
        try:
            after_sequence = int(last_event_id)
            if after_sequence < 0:
                raise ValueError
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail="Last-Event-ID must be a non-negative sequence number.",
            ) from exc

    subscription: EventSubscription = await event_broker.subscribe(
        analysis_id,
        after_sequence,
    )
    persisted_events = list(
        await session.scalars(
            select(AnalysisEvent)
            .where(
                AnalysisEvent.analysis_id == analysis_id,
                AnalysisEvent.sequence > after_sequence,
            )
            .order_by(AnalysisEvent.sequence)
        )
    )

    async def event_stream():
        last_sequence = after_sequence
        try:
            for record in persisted_events:
                event = ProgressEvent(
                    analysis_id=record.analysis_id,
                    event=record.event,
                    status=record.status,
                    message=record.message,
                    sequence=record.sequence,
                    timestamp=record.timestamp,
                    agent=record.agent,
                    claim_id=record.claim_id,
                )
                yield _format_sse(event)
                last_sequence = event.sequence
                if event.event in _TERMINAL_EVENTS:
                    return

            if subscription.terminal:
                return

            while True:
                if await request.is_disconnected():
                    return
                try:
                    event = await asyncio.wait_for(
                        subscription.queue.get(),
                        timeout=_HEARTBEAT_SECONDS,
                    )
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"
                    continue
                if event is None:
                    return
                if event.sequence <= last_sequence:
                    continue
                yield _format_sse(event)
                last_sequence = event.sequence
                if event.event in _TERMINAL_EVENTS:
                    return
        finally:
            await event_broker.unsubscribe(analysis_id, subscription)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


__all__ = ["EventBroker", "event_broker", "router"]
