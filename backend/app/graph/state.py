import operator
from typing import Annotated, Literal, TypedDict

from app.schemas.claims import ClaimsExtractionResult
from app.schemas.deck import DeckContent
from app.graph.events import ProgressEvent

AnalysisStatus = Literal["pending", "running", "completed", "failed"]


class InvestmentAnalysisState(TypedDict):
    analysis_id: str
    document_path: str
    document_name: str
    deck_content: DeckContent | None
    claims: ClaimsExtractionResult | None
    current_step: str
    status: AnalysisStatus
    errors: Annotated[list[str], operator.add]
    progress_events: Annotated[list[ProgressEvent], operator.add]
