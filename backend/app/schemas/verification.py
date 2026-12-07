from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.research import FindingStance, ResearchStatus, SourceType

VerificationStatus = Literal[
    "supported",
    "contradicted",
    "unverifiable",
    "needs_review",
]
VerdictSource = Literal["system", "analyst"]
NumericComparisonStatus = Literal["match", "mismatch", "not_comparable"]
VerificationRunStatus = Literal[
    "not_started",
    "running",
    "completed",
    "partial",
    "failed",
    "skipped",
    "incomplete",
]


class VerificationClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str = Field(min_length=1)
    claim_text: str = Field(min_length=1)
    category: str
    claim_type: Literal["factual", "forward_looking", "opinion", "vague"] = "factual"
    entity: str = Field(min_length=1)
    slide_number: int | None = Field(default=None, ge=1)


class StoredFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    finding_id: str = Field(min_length=1)
    claim_id: str = Field(min_length=1)
    source_id: str = Field(min_length=1)
    source_url: str = Field(min_length=1)
    source_title: str
    source_type: SourceType
    publication_date: str | None = None
    retrieved_at: datetime
    credibility: Literal["high", "medium", "low", "unrated"]
    relevance: float = Field(ge=0, le=1)
    stance: FindingStance
    evidence_text: str
    source_content: str
    limitations: str | None = None
    research_status: ResearchStatus


class FindingInterpretation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    finding_id: str = Field(min_length=1)
    directness: float = Field(ge=0, le=1)
    entity_matches: bool
    period_matches: bool
    rationale: str = Field(min_length=1)
    limitations: list[str] = Field(default_factory=list)


class CriticAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    credible_reason_exists: bool
    reason: str = Field(min_length=1)
    evidence_ids: list[str] = Field(default_factory=list)


class CriticTrace(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["completed", "failed"]
    assessment: CriticAssessment | None = None
    error: str | None = None


class FindingEvaluationTrace(BaseModel):
    model_config = ConfigDict(extra="forbid")

    finding_id: str
    source_id: str
    registrable_domain: str | None
    independent_source_group: str
    credibility_score: float = Field(ge=0, le=1)
    relevance: float = Field(ge=0, le=1)
    directness: float = Field(ge=0, le=1)
    entity_matches: bool
    period_matches: bool
    recency_score: float = Field(ge=0, le=1)
    stance: FindingStance
    effective_stance: Literal["supports", "contradicts", "neutral", "unclear"]
    numeric_comparison: NumericComparisonStatus | None = None
    limitations: list[str] = Field(default_factory=list)
    interpretation: str


class NumericComparisonTrace(BaseModel):
    model_config = ConfigDict(extra="forbid")

    finding_id: str
    status: NumericComparisonStatus
    claimed_text: str | None = None
    found_text: str | None = None
    claimed_value: Decimal | None = None
    found_value: Decimal | None = None
    reason: str


class VerificationCheckTrace(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rules_fired: list[str] = Field(default_factory=list)
    finding_evaluations: list[FindingEvaluationTrace] = Field(default_factory=list)
    numeric_comparisons: list[NumericComparisonTrace] = Field(default_factory=list)
    independent_source_count: int = Field(default=0, ge=0)
    initial_verifier_output: dict[str, object] | None = None
    critic_output: CriticTrace | None = None


class VerdictDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: VerificationStatus
    reason: str
    rules_fired: list[str]
    evidence_ids: list[str]
    missing_usable_evidence: bool
    uncertainty_factor: float = Field(ge=0, le=1)


class VerificationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str = Field(min_length=1)
    status: VerificationStatus
    confidence: float = Field(ge=0, le=1)
    rationale: str = Field(min_length=1)
    evidence_ids: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    verdict_source: VerdictSource = "system"
    needs_human_review_reason: str | None = None
    check_trace: VerificationCheckTrace


class VerificationClaimOut(BaseModel):
    claim_id: str
    status: VerificationStatus | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    rationale: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    verdict_source: VerdictSource | None = None
    needs_human_review_reason: str | None = None
    critic_output: CriticTrace | None = None
    check_trace: VerificationCheckTrace | None = None
    verification_error: str | None = None


class VerificationSummary(BaseModel):
    status: VerificationRunStatus
    total_claims: int = Field(ge=0)
    verified: int = Field(ge=0)
    failed: int = Field(ge=0)
    pending: int = Field(ge=0)
    skipped: int = Field(ge=0)
    by_status: dict[VerificationStatus, int]


class VerificationResponse(BaseModel):
    analysis_id: str
    summary: VerificationSummary
    claims: list[VerificationClaimOut]


class VerificationAccepted(BaseModel):
    analysis_id: str
    status: Literal["running"]


class NumericValue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    original_text: str
    value: Decimal
    currency: Literal["USD", "INR", "EUR", "GBP"] | None = None
    unit: str | None = None
    period: str | None = None


class NumericComparison(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: NumericComparisonStatus
    reason: str
    claimed: NumericValue | None = None
    found: NumericValue | None = None
