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


def create_progress_event(
    analysis_id: str,
    event: ProgressEventName,
    status: ProgressStatus,
    message: str,
    sequence: int,
) -> ProgressEvent:
    return ProgressEvent(
        analysis_id=analysis_id,
        event=event,
        status=status,
        message=message,
        sequence=sequence,
        timestamp=datetime.now(timezone.utc),
    )
