from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SourceType = Literal[
    "regulatory_filing",
    "government",
    "industry_report",
    "news",
    "company_website",
    "encyclopedia",
    "patent_database",
    "blog_or_forum",
    "other",
]
FindingStance = Literal["supports", "contradicts", "neutral", "unclear"]
ClaimType = Literal["factual", "forward_looking", "opinion", "vague"]
ResearchStatus = Literal[
    "queued",
    "running",
    "evidence_found",
    "no_relevant_evidence",
    "provider_unavailable",
    "research_failed",
    "not_researchable",
    "budget_exhausted",
]
TERMINAL_RESEARCH_TASK_STATUSES = frozenset(
    {
        "evidence_found",
        "no_relevant_evidence",
        "provider_unavailable",
        "research_failed",
        "not_researchable",
        "budget_exhausted",
    }
)


class ResearchTaskMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str = Field(min_length=1)
    entity: str | None = None
    metric: str | None = None
    value: str | None = None
    time_period: str | None = None
    claim_type: ClaimType


class ResearchTaskMetadataBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tasks: list[ResearchTaskMetadata]


class ResearchTaskInput(BaseModel):
    task_id: str
    claim_id: str
    claim_text: str
    category: str
    agent: str
    entity: str
    metric: str | None
    value: str | None
    time_period: str | None
    source_slide: int
    source_quote: str
    claim_type: ClaimType
    research_instructions: str
    today: str


class ResearchProviderResult(BaseModel):
    title: str
    url: str
    content: str
    source_type: SourceType
    publication_date: str | None = None
    retrieved_at: datetime


class ResearchFindingProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    finding_summary: str = Field(min_length=1)
    evidence_text: str = Field(min_length=1)
    stance: FindingStance
    stance_rationale: str = Field(min_length=1)
    source_url: str = Field(min_length=1)
    relevance: float = Field(ge=0, le=1)


class ResearchFindingBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    findings: list[ResearchFindingProposal]


class ResearchTaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    claim_id: str
    agent: str
    status: ResearchStatus
    entity: str
    metric: str | None
    value: str | None
    time_period: str | None
    query_count: int
    fetch_count: int
    discarded_findings: int
    error_message: str | None
    started_at: datetime | None
    finished_at: datetime | None


class ResearchFindingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    finding_id: str
    claim_id: str
    task_id: str
    agent_name: str
    finding_summary: str
    evidence_text: str
    stance: FindingStance
    stance_rationale: str
    source_title: str
    source_url: str
    source_type: SourceType
    publication_date: str | None
    retrieved_at: datetime
    relevance: float
    credibility: Literal["high", "medium", "low", "unrated"]
    credibility_reason: str
    research_status: ResearchStatus
    limitations: str | None


class ResearchStatusCounts(BaseModel):
    evidence_found: int = 0
    no_relevant_evidence: int = 0
    provider_unavailable: int = 0
    research_failed: int = 0
    not_researchable: int = 0
    budget_exhausted: int = 0


class ResearchAnalysisOut(BaseModel):
    analysis_id: str
    status: Literal["not_started", "running", "completed", "partial", "failed"]
    total_tasks: int
    completed_tasks: int
    counts: ResearchStatusCounts
    findings: list[ResearchFindingOut]
