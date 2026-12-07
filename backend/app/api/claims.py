from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.connection import get_session
from app.database.models import AnalysisRun, ClaimRecord
from app.schemas.claims import ClaimResponse, ClaimsResponse

router = APIRouter(tags=["claims"])


@router.get("/api/analyses/{analysis_id}/claims", response_model=ClaimsResponse)
@router.get("/claims/{analysis_id}", response_model=ClaimsResponse)
async def get_analysis_claims(
    analysis_id: str,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ClaimsResponse:
    analysis = await session.get(AnalysisRun, analysis_id)
    if analysis is None:
        raise HTTPException(status_code=404, detail="Analysis not found")

    result = await session.scalars(
        select(ClaimRecord)
        .where(ClaimRecord.analysis_id == analysis_id)
        .order_by(ClaimRecord.slide_number, ClaimRecord.claim_id)
    )
    claims = [
        ClaimResponse(
            claim_id=row.claim_id,
            claim_text=row.claim_text,
            category=row.category,
            slide_number=row.slide_number,
            exact_quote=row.exact_quote,
            context=row.context,
            status=row.status,
            confidence=row.confidence,
        )
        for row in result
    ]
    return ClaimsResponse(
        analysis_id=analysis_id,
        status=analysis.status,
        total_claims=len(claims),
        claims=claims,
    )
