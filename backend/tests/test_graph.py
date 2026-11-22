import asyncio

from app.graph import nodes
from app.graph.workflow import run_analysis
from app.schemas.claims import ClaimsExtractionResult, ExtractedClaim
from app.schemas.deck import DeckContent, SlideContent
from app.services.deck_parser import DeckParseError


def sample_deck():
    return DeckContent(
        document_name="northstar.pdf",
        file_type="pdf",
        slides=[
            SlideContent(
                slide_number=1,
                text="Northstar serves 120 clinics.",
            )
        ],
    )


def sample_claims():
    return ClaimsExtractionResult(
        document_name="northstar.pdf",
        total_claims=1,
        claims=[
            ExtractedClaim(
                claim_id="claim-1",
                claim_text="Northstar serves 120 clinics.",
                category="traction",
                slide_number=1,
                exact_quote="Northstar serves 120 clinics.",
            )
        ],
    )


class MockClaimsAnalyst:
    def __init__(self, result=None, error=None):
        self.result = result or sample_claims()
        self.error = error
        self.received_deck = None

    async def extract_claims(self, deck_content):
        self.received_deck = deck_content
        if self.error:
            raise self.error
        return self.result


def install_mocks(monkeypatch, *, deck=None, parser_error=None, claims_error=None):
    parser_calls = []
    analyst = MockClaimsAnalyst(error=claims_error)

    def mock_parse_deck(document_path):
        parser_calls.append(document_path)
        if parser_error:
            raise parser_error
        return deck or sample_deck()

    monkeypatch.setattr(nodes, "parse_deck", mock_parse_deck)
    monkeypatch.setattr(nodes, "ClaimsAnalystAgent", lambda: analyst)

    class MockResearchCoordinator:
        async def run(self, *args, **kwargs):
            return []

    monkeypatch.setattr(
        nodes,
        "_create_research_coordinator",
        MockResearchCoordinator,
    )
    return parser_calls, analyst


def test_successful_graph_execution_updates_state_and_event_order(monkeypatch):
    parser_calls, analyst = install_mocks(monkeypatch)
    published_events = []

    async def publish(event):
        published_events.append(event)

    state = asyncio.run(
        run_analysis(
            "analysis-123",
            "C:\\decks\\northstar.pdf",
            event_callback=publish,
        )
    )

    assert parser_calls == ["C:\\decks\\northstar.pdf"]
    assert analyst.received_deck == sample_deck()
    assert state["analysis_id"] == "analysis-123"
    assert state["document_name"] == "northstar.pdf"
    assert state["deck_content"] == sample_deck()
    assert state["claims"] == sample_claims()
    assert state["current_step"] == "complete_analysis"
    assert state["status"] == "completed"
    assert state["errors"] == []
    assert [event.event for event in state["progress_events"]] == [
        "analysis_started",
        "parsing_started",
        "parsing_completed",
        "claims_extraction_started",
        "claims_extraction_completed",
        "done",
    ]
    assert [event.sequence for event in state["progress_events"]] == [1, 2, 3, 4, 5, 6]
    assert all(event.analysis_id == "analysis-123" for event in state["progress_events"])
    assert published_events == state["progress_events"]


def test_parser_failure_routes_to_error_handler(monkeypatch):
    install_mocks(monkeypatch, parser_error=DeckParseError("private path/detail"))

    state = asyncio.run(run_analysis("analysis-parse-fail", "invalid.pdf"))

    assert state["status"] == "failed"
    assert state["current_step"] == "handle_error"
    assert state["claims"] is None
    assert state["progress_events"][-1].event == "analysis_failed"
    assert state["progress_events"][-1].status == "failed"
    assert "private path" not in state["progress_events"][-1].message
    assert [event.event for event in state["progress_events"]] == [
        "analysis_started",
        "parsing_started",
        "analysis_failed",
    ]


def test_claims_failure_routes_to_error_handler(monkeypatch):
    install_mocks(
        monkeypatch,
        claims_error=RuntimeError("internal provider details"),
    )

    state = asyncio.run(run_analysis("analysis-claims-fail", "northstar.pdf"))

    assert state["status"] == "failed"
    assert state["current_step"] == "handle_error"
    assert state["deck_content"] == sample_deck()
    assert state["claims"] is None
    assert state["errors"] == ["Claim extraction failed."]
    assert [event.event for event in state["progress_events"]] == [
        "analysis_started",
        "parsing_started",
        "parsing_completed",
        "claims_extraction_started",
        "analysis_failed",
    ]
    assert "internal provider details" not in state["progress_events"][-1].message


def test_progress_events_have_timestamp_and_status(monkeypatch):
    install_mocks(monkeypatch)

    state = asyncio.run(run_analysis("analysis-events", "northstar.pdf"))

    assert state["progress_events"][0].timestamp is not None
    assert state["progress_events"][0].status == "running"
    assert state["progress_events"][-1].status == "completed"


def test_parser_failure_does_not_invoke_claims_analyst(monkeypatch):
    _, analyst = install_mocks(monkeypatch, parser_error=FileNotFoundError())

    state = asyncio.run(run_analysis("analysis-missing", "missing.pdf"))

    assert state["status"] == "failed"
    assert analyst.received_deck is None
    assert state["errors"] == ["The document file could not be found."]


def test_run_analysis_is_independent_of_fastapi(monkeypatch):
    install_mocks(monkeypatch)

    state = asyncio.run(run_analysis("analysis-standalone", "northstar.pdf"))

    assert state["status"] == "completed"
    assert state["analysis_id"] == "analysis-standalone"
