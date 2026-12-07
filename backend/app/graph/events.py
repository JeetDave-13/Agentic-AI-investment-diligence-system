from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict

ProgressStatus = Literal["running", "completed", "failed"]
ProgressEventName = Literal[
    "analysis_started",
    "parsing_started",
    "parsing_completed",
    "claims_extraction_started",
    "claims_extraction_completed",
    "research_agents",
    "verification_agent_started",
    "claim_verification_started",
    "claim_verification_completed",
    "verification_agent_completed",
    "verification_agent_failed",
    "consistency_agent_started",
    "consistency_agent_progress",
    "consistency_agent_completed",
    "consistency_agent_failed",
    "done",
    "analysis_failed",
]


class ProgressEvent(BaseModel):
    model_config = ConfigDict(frozen=True)

    analysis_id: str
    event: ProgressEventName
    status: ProgressStatus
    message: str
    sequence: int
    timestamp: datetime
    agent: str | None = None
    claim_id: str | None = None


def create_progress_event(
    analysis_id: str,
    event: ProgressEventName,
    status: ProgressStatus,
    message: str,
    sequence: int,
    agent: str | None = None,
    claim_id: str | None = None,
) -> ProgressEvent:
    return ProgressEvent(
        analysis_id=analysis_id,
        event=event,
        status=status,
        message=message,
        sequence=sequence,
        timestamp=datetime.now(timezone.utc),
        agent=agent,
        claim_id=claim_id,
    )
