from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

ConsistencyRunStatus = Literal[
    "not_started",
    "running",
    "completed",
    "partial",
    "failed",
    "skipped",
    "interrupted",
]
ConsistencyFindingKind = Literal["inconsistency", "coverage_warning"]
ConsistencyAssessment = Literal[
    "confirmed_inconsistency",
    "possible_inconsistency",
    "coverage_warning",
]
ConsistencyCategory = Literal[
    "financial_inconsistency",
    "traction_inconsistency",
    "market_size_inconsistency",
    "conflicting_evidence",
    "unsupported_material_claim",
    "timeline_inconsistency",
    "research_coverage_limitation",
]
RedFlagSeverity = Literal["low", "medium", "high", "critical"]


class MetricRelationship(BaseModel):
    model_config = ConfigDict(extra="forbid")

    same_metric: bool
    same_scope: bool
    same_milestone: bool = False


class ConsistencyEvidenceReference(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["pitch_deck_claim", "research_finding"]
    claim_id: str = Field(min_length=1)
    finding_id: str | None = None
    source_id: str | None = None
    source_url: str | None = None
    excerpt: str = Field(min_length=1)
    slide_number: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def validate_reference_shape(self) -> "ConsistencyEvidenceReference":
        if self.kind == "pitch_deck_claim":
            if any((self.finding_id, self.source_id, self.source_url)):
                raise ValueError("Pitch-deck references cannot include research IDs.")
        elif not all((self.finding_id, self.source_id, self.source_url)):
            raise ValueError("Research references require finding, source, and URL IDs.")
        return self


class ConsistencyFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    finding_id: str = Field(min_length=1)
    rule_id: str = Field(min_length=1)
    is_red_flag: bool = True
    kind: ConsistencyFindingKind
    assessment_status: ConsistencyAssessment
    category: ConsistencyCategory
    severity: RedFlagSeverity
    title: str = Field(min_length=1)
    description: str = Field(min_length=1)
    related_claim_ids: list[str] = Field(min_length=1)
    related_verification_result_ids: list[str] = Field(default_factory=list)
    supporting_finding_ids: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    slide_numbers: list[int] = Field(default_factory=list)
    quoted_text: list[str] = Field(default_factory=list)
    evidence_references: list[ConsistencyEvidenceReference] = Field(min_length=1)
    why_it_matters: str = Field(min_length=1)
    confidence: float = Field(ge=0, le=1)
    recommended_human_review_action: str = Field(min_length=1)


class ConsistencyRunSummary(BaseModel):
    status: ConsistencyRunStatus
    started_at: datetime | None = None
    finished_at: datetime | None = None
    total_findings: int = Field(default=0, ge=0)
    red_flag_count: int = Field(default=0, ge=0)
    coverage_warning_count: int = Field(default=0, ge=0)
    failed_checks: int = Field(default=0, ge=0)
    error_message: str | None = None


class ConsistencyResponse(BaseModel):
    analysis_id: str
    run: ConsistencyRunSummary
    findings: list[ConsistencyFinding]


class RedFlagsResponse(BaseModel):
    analysis_id: str
    run: ConsistencyRunSummary
    red_flags: list[ConsistencyFinding]
