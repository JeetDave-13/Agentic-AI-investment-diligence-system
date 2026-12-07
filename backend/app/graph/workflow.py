from pathlib import Path
from collections.abc import Awaitable, Callable
from langgraph.graph import END, START, StateGraph

from app.graph.events import ProgressEvent, create_progress_event
from app.graph.nodes import (
    complete_analysis,
    consistency_agent,
    extract_claims,
    handle_error,
    parse_document,
    research_agents,
    verification_agent,
)
from app.graph.state import InvestmentAnalysisState
from app.schemas.claims import ClaimsExtractionResult


def _route_after_step(state: InvestmentAnalysisState) -> str:
    if state["status"] == "failed":
        return "handle_error"
    return "continue"


def build_workflow(
    event_callback: Callable[[ProgressEvent], Awaitable[None]] | None = None,
    claims_ready_callback: (
        Callable[[ClaimsExtractionResult], Awaitable[None]] | None
    ) = None,
):
    """Build the parse, research, verification, and consistency graph."""
    graph = StateGraph(InvestmentAnalysisState)

    async def run_research(state: InvestmentAnalysisState):
        return await research_agents(
            state,
            event_callback,
            claims_ready_callback,
        )

    async def run_verification(state: InvestmentAnalysisState):
        return await verification_agent(state, event_callback)

    async def run_consistency(state: InvestmentAnalysisState):
        return await consistency_agent(state, event_callback)

    graph.add_node("parse_document", parse_document)
    graph.add_node("extract_claims", extract_claims)
    graph.add_node("research_agents", run_research)
    graph.add_node("verification_agent", run_verification)
    graph.add_node("consistency_agent", run_consistency)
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
        {"continue": "research_agents", "handle_error": "handle_error"},
    )
    graph.add_conditional_edges(
        "research_agents",
        _route_after_step,
        {"continue": "verification_agent", "handle_error": "handle_error"},
    )
    graph.add_conditional_edges(
        "verification_agent",
        _route_after_step,
        {"continue": "consistency_agent", "handle_error": "handle_error"},
    )
    graph.add_conditional_edges(
        "consistency_agent",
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
    claims_ready_callback: (
        Callable[[ClaimsExtractionResult], Awaitable[None]] | None
    ) = None,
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
        "verification_summary": None,
        "consistency_summary": None,
        "errors": [],
        "progress_events": [started],
    }
    published_sequences: set[int] = set()

    async def publish_once(event: ProgressEvent) -> None:
        if event_callback is None or event.sequence in published_sequences:
            return
        published_sequences.add(event.sequence)
        await event_callback(event)

    graph = build_workflow(
        publish_once if event_callback else None,
        claims_ready_callback,
    )
    if event_callback is None:
        return await graph.ainvoke(initial_state)

    await publish_once(started)
    final_state: InvestmentAnalysisState = initial_state
    async for current_state in graph.astream(initial_state, stream_mode="values"):
        for event in current_state["progress_events"]:
            await publish_once(event)
        final_state = current_state
    return final_state
