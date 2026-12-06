from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class VerificationConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    source_credibility_weight: Decimal = Field(default=Decimal("0.25"), ge=0)
    relevance_weight: Decimal = Field(default=Decimal("0.20"), ge=0)
    directness_weight: Decimal = Field(default=Decimal("0.20"), ge=0)
    independent_agreement_weight: Decimal = Field(default=Decimal("0.20"), ge=0)
    recency_weight: Decimal = Field(default=Decimal("0.15"), ge=0)

    credible_relevance_threshold: float = Field(default=0.25, ge=0, le=1)
    minimum_credible_source_score: float = Field(default=0.60, ge=0, le=1)
    directness_threshold: float = Field(default=0.60, ge=0, le=1)
    decision_confidence_threshold: float = Field(default=0.60, ge=0, le=1)
    missing_evidence_confidence_cap: float = Field(default=0.49, ge=0, le=1)
    recency_window_days: int = Field(default=1825, gt=0)
    conflicting_evidence_dominance_ratio: Decimal = Field(
        default=Decimal("1.5"),
        gt=1,
    )
    high_credibility_score: float = Field(default=0.85, ge=0, le=1)
    medium_credibility_score: float = Field(default=0.65, ge=0, le=1)
    low_credibility_score: float = Field(default=0.25, ge=0, le=1)
    unrated_credibility_score: float = Field(default=0, ge=0, le=1)

    numeric_tolerance: Decimal = Field(default=Decimal("0.10"), ge=0, lt=1)
    approximate_market_tolerance: Decimal = Field(
        default=Decimal("0.25"),
        ge=0,
        lt=1,
    )

    critic_enabled: bool = True
    critic_failure_policy: Literal["warning", "error"] = "warning"

    @model_validator(mode="after")
    def validate_confidence_weights(self) -> "VerificationConfig":
        weights = (
            self.source_credibility_weight,
            self.relevance_weight,
            self.directness_weight,
            self.independent_agreement_weight,
            self.recency_weight,
        )
        if sum(weights) <= 0:
            raise ValueError("At least one verification confidence weight must be positive.")
        if not (
            self.high_credibility_score
            >= self.medium_credibility_score
            >= self.low_credibility_score
            >= self.unrated_credibility_score
        ):
            raise ValueError(
                "Source credibility scores must be ordered high, medium, low, unrated."
            )
        return self
