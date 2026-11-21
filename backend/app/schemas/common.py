from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

AnalysisStatus = Literal["queued", "running", "completed", "failed"]


class AnalysisAccepted(BaseModel):
    analysis_id: str
    status: Literal["queued"]


class AnalysisOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    company_name: str
    context: str | None = None
    filename: str
    status: AnalysisStatus
    # None until claim extraction has actually run.
    claim_count: int | None = None
    created_at: datetime


class HealthOut(BaseModel):
    status: Literal["ok"]
    environment: str
