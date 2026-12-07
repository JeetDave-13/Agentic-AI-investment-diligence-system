from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from app.schemas.deck import DeckContent, SlideContent as DeckSlide
from app.schemas.common import AnalysisStatus

ClaimCategory = Literal[
    "market",
    "market_size",
    "financial",
    "financials",
    "traction",
    "technology",
    "competition",
    "team",
    "business_model",
    "other",
]


class ExtractedClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str = Field(min_length=1)
    claim_text: str = Field(min_length=1)
    category: ClaimCategory
    slide_number: int = Field(ge=1)
    exact_quote: str = Field(min_length=1)
    context: str | None = None


class ClaimsExtractionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_name: str
    total_claims: int = Field(ge=0)
    claims: list[ExtractedClaim]

    @model_validator(mode="after")
    def validate_counts_and_ids(self) -> "ClaimsExtractionResult":
        if self.total_claims != len(self.claims):
            raise ValueError("total_claims must match the number of claims")
        claim_ids = [claim.claim_id for claim in self.claims]
        if len(claim_ids) != len(set(claim_ids)):
            raise ValueError("claim_id values must be unique")
        return self


class ClaimResponse(ExtractedClaim):
    status: Literal[
        "supported",
        "contradicted",
        "unverifiable",
        "needs_review",
    ] | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)


class ClaimsResponse(BaseModel):
    analysis_id: str
    status: AnalysisStatus
    total_claims: int = Field(ge=0)
    claims: list[ClaimResponse]
