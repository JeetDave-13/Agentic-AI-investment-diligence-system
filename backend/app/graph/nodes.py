import asyncio
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from app.agents.claims_analyst import ClaimsAnalystAgent, ClaimsExtractionError
from app.graph.events import (
    ProgressEvent,
    ProgressEventName,
    ProgressStatus,
    create_progress_event,
)
from app.schemas.claims import ClaimsExtractionResult
from app.services.deck_parser import (
    DeckParseError,
    EmptyDocumentError,
    UnsupportedDocumentError,
    parse_deck,
)
from app.services.verification_runner import VerificationCoordinator
from app.services.consistency_runner import ConsistencyCoordinator


def _create_research_coordinator():
    from app.services.research_runner import ResearchCoordinator

    return ResearchCoordinator()


def _event(
    state: Mapping[str, Any],
    event_name: ProgressEventName,
    status: ProgressStatus,
    message: str,
) -> ProgressEvent:
    return create_progress_event(
        analysis_id=state["analysis_id"],
        event=event_name,
        status=status,
        message=message,
        sequence=len(state.get("progress_events", [])) + 1,
    )


def _safe_error(stage: str, error: Exception) -> str:
    if stage == "parse":
        if isinstance(error, FileNotFoundError):
            return "The document file could not be found."
        if isinstance(error, UnsupportedDocumentError):
            return "Unsupported document format. Provide a PDF or PPTX file."
        if isinstance(error, EmptyDocumentError):
            return (
                "The document is empty or scanned/image-only; OCR is not supported."
            )
        if isinstance(error, DeckParseError):
            return "The document could not be parsed. Check that it is valid and not password-protected."
        return "The document could not be parsed. Check that it is a valid PDF or PPTX."

    if isinstance(error, ClaimsExtractionError):
        if "model request failed" in str(error).lower():
            return "The configured model providers could not complete claim extraction."
        return "The Claims Analyst returned invalid claim data after correction."
    return "Claim extraction failed."


async def parse_document(state: dict[str, Any]) -> dict[str, Any]:
    started = _event(
        state,
        "parsing_started",
        "running",
        "Parsing the pitch deck.",
    )
    try:
        deck_content = await asyncio.to_thread(parse_deck, state["document_path"])
    except Exception as exc:
        return {
            "current_step": "parse_document",
            "status": "failed",
            "errors": [_safe_error("parse", exc)],
            "progress_events": [started],
        }

    return {
        "document_name": deck_content.document_name,
        "deck_content": deck_content,
        "current_step": "parse_document",
        "status": "running",
        "progress_events": [
            started,
            _event(
                {**state, "progress_events": [*state.get("progress_events", []), started]},
                "parsing_completed",
                "completed",
                "Pitch deck parsing completed.",
            ),
        ],
    }


async def extract_claims(state: dict[str, Any]) -> dict[str, Any]:
    started = _event(
        state,
        "claims_extraction_started",
        "running",
        "Extracting verifiable business claims.",
    )
    deck_content = state.get("deck_content")
    if deck_content is None:
        return {
            "current_step": "extract_claims",
            "status": "failed",
            "errors": ["Claims extraction cannot run without parsed deck content."],
            "progress_events": [started],
        }

    try:
        result = await ClaimsAnalystAgent().extract_claims(deck_content)
        claims = ClaimsExtractionResult.model_validate(result)
    except Exception as exc:
        return {
            "current_step": "extract_claims",
            "status": "failed",
            "errors": [_safe_error("claims", exc)],
            "progress_events": [started],
        }

    completed = _event(
        {**state, "progress_events": [*state.get("progress_events", []), started]},
        "claims_extraction_completed",
        "completed",
        f"Extracted {claims.total_claims} claims.",
    )
    return {
        "claims": claims,
        "current_step": "extract_claims",
        "status": "running",
        "progress_events": [started, completed],
    }


async def complete_analysis(state: dict[str, Any]) -> dict[str, Any]:
    event = _event(
        state,
        "done",
        "completed",
        "Pitch deck analysis completed.",
    )
    return {
        "current_step": "complete_analysis",
        "status": "completed",
        "progress_events": [event],
    }


async def research_agents(
    state: dict[str, Any],
    event_callback: Callable[[ProgressEvent], Awaitable[None]] | None = None,
    claims_ready_callback: Callable[
        [ClaimsExtractionResult], Awaitable[None]
    ] | None = None,
) -> dict[str, Any]:
    claims = state.get("claims")
    if claims is None:
        return {
            "current_step": "research_agents",
            "status": "failed",
            "errors": ["Research cannot run without extracted claims."],
        }

    if claims_ready_callback is not None:
        await claims_ready_callback(claims)

    events = await _create_research_coordinator().run(
        state["analysis_id"],
        claims,
        prior_events=state.get("progress_events", []),
        event_callback=event_callback,
    )
    return {
        "current_step": "research_agents",
        "status": "running",
        "progress_events": events,
    }


async def verification_agent(
    state: dict[str, Any],
    event_callback: Callable[[ProgressEvent], Awaitable[None]] | None = None,
) -> dict[str, Any]:
    summary, events = await VerificationCoordinator().run(
        state["analysis_id"],
        prior_events=state.get("progress_events", []),
        event_callback=event_callback,
    )
    return {
        "current_step": "verification_agent",
        "status": "running",
        "verification_summary": summary,
        "progress_events": events,
    }


async def consistency_agent(
    state: dict[str, Any],
    event_callback: Callable[[ProgressEvent], Awaitable[None]] | None = None,
) -> dict[str, Any]:
    summary, events = await ConsistencyCoordinator().run(
        state["analysis_id"],
        state.get("verification_summary"),
        prior_events=state.get("progress_events", []),
        event_callback=event_callback,
    )
    return {
        "current_step": "consistency_agent",
        "status": "running",
        "consistency_summary": summary,
        "progress_events": events,
    }


async def handle_error(state: dict[str, Any]) -> dict[str, Any]:
    errors = state.get("errors", [])
    message = errors[-1] if errors else "The analysis could not be completed."
    event = _event(
        state,
        "analysis_failed",
        "failed",
        message,
    )
    return {
        "current_step": "handle_error",
        "status": "failed",
        "progress_events": [event],
    }
