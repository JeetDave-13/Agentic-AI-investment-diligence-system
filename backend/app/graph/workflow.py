from pathlib import Path
from collections.abc import Awaitable, Callable
from typing import Any

from langgraph.graph import END, START, StateGraph

from app.graph.events import ProgressEvent, create_progress_event
from app.graph.nodes import (
    complete_analysis,
    extract_claims,
    handle_error,
    parse_document,
)
from app.graph.state import InvestmentAnalysisState


def _route_after_step(state: InvestmentAnalysisState) -> str:
    if state["status"] == "failed":
        return "handle_error"
    return "continue"


def build_workflow():
    """Build the in-memory parse-and-extract graph (no checkpointing enabled)."""
    graph = StateGraph(InvestmentAnalysisState)
    graph.add_node("parse_document", parse_document)
    graph.add_node("extract_claims", extract_claims)
    graph.add_node("complete_analysis", complete_analysis)
    graph.add_node("handle_error", handle_error)

    graph.add_edge(START, "parse_document")
    graph.add_conditional_edges(
        "parse_document",
        _route_after_step,
        {"continue": "extract_claims", "handle_error": "handle_error"},
    )
    graph.add_conditional_edges(
        "extract_claims",
        _route_after_step,
        {"continue": "complete_analysis", "handle_error": "handle_error"},
    )
    graph.add_edge("complete_analysis", END)
    graph.add_edge("handle_error", END)
    return graph.compile()


async def run_analysis(
    analysis_id: str,
    document_path: str,
    event_callback: Callable[[ProgressEvent], Awaitable[None]] | None = None,
) -> InvestmentAnalysisState:
    started = create_progress_event(
        analysis_id=analysis_id,
        event="analysis_started",
        status="running",
        message="Analysis started.",
        sequence=1,
    )
    initial_state: InvestmentAnalysisState = {
        "analysis_id": analysis_id,
        "document_path": document_path,
        "document_name": Path(document_path).name,
        "deck_content": None,
        "claims": None,
        "current_step": "starting",
        "status": "running",
        "errors": [],
        "progress_events": [started],
    }
    graph = build_workflow()
    if event_callback is None:
        return await graph.ainvoke(initial_state)

    await event_callback(started)
    final_state: InvestmentAnalysisState = initial_state
    published_count = 1
    async for current_state in graph.astream(initial_state, stream_mode="values"):
        new_events = current_state["progress_events"][published_count:]
        for event in new_events:
            await event_callback(event)
        published_count += len(new_events)
        final_state = current_state
    return final_state
