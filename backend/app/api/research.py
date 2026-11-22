from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.connection import get_session
from app.database.models import (
    AnalysisRun,
    ClaimRecord,
    ResearchFindingRecord,
    ResearchTaskRecord,
)
from app.schemas.research import (
    ResearchAnalysisOut,
    ResearchFindingOut,
    ResearchStatusCounts,
    ResearchTaskOut,
)

router = APIRouter(prefix="/research", tags=["research"])
_TERMINAL_TASK_STATUSES = {
    "evidence_found",
    "no_relevant_evidence",
    "provider_unavailable",
    "research_failed",
    "not_researchable",
    "budget_exhausted",
}


async def _require_analysis(session: AsyncSession, analysis_id: str) -> AnalysisRun:
    analysis = await session.get(AnalysisRun, analysis_id)
    if analysis is None:
        raise HTTPException(status_code=404, detail="Analysis not found")
    return analysis


async def _list_findings(
    session: AsyncSession,
    analysis_id: str,
    claim_id: str | None = None,
) -> list[ResearchFindingOut]:
    statement = select(ResearchFindingRecord).where(
        ResearchFindingRecord.analysis_id == analysis_id
    )
    if claim_id is not None:
        statement = statement.where(ResearchFindingRecord.claim_id == claim_id)
    statement = statement.order_by(
        ResearchFindingRecord.claim_id,
        ResearchFindingRecord.relevance.desc(),
        ResearchFindingRecord.finding_id,
    )
    rows = await session.scalars(statement)
    return [ResearchFindingOut.model_validate(row) for row in rows]


@router.get("/{analysis_id}", response_model=ResearchAnalysisOut)
async def get_research_analysis(
    analysis_id: str,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ResearchAnalysisOut:
    analysis = await _require_analysis(session, analysis_id)
    tasks = list(
        await session.scalars(
            select(ResearchTaskRecord)
            .where(ResearchTaskRecord.analysis_id == analysis_id)
            .order_by(ResearchTaskRecord.agent, ResearchTaskRecord.claim_id)
        )
    )
    findings = await _list_findings(session, analysis_id)
    statuses = [task.status for task in tasks]
    counts = ResearchStatusCounts(
        evidence_found=statuses.count("evidence_found"),
        no_relevant_evidence=statuses.count("no_relevant_evidence"),
        provider_unavailable=statuses.count("provider_unavailable"),
        research_failed=statuses.count("research_failed"),
        not_researchable=statuses.count("not_researchable"),
        budget_exhausted=statuses.count("budget_exhausted"),
    )
    if analysis.status == "failed":
        status = "failed"
    elif not tasks:
        status = "not_started"
    elif any(task_status not in _TERMINAL_TASK_STATUSES for task_status in statuses):
        status = "running"
    elif any(
        task_status in {"provider_unavailable", "research_failed", "not_researchable", "budget_exhausted"}
        for task_status in statuses
    ):
        status = "partial"
    else:
        status = "completed"
    return ResearchAnalysisOut(
        analysis_id=analysis_id,
        status=status,
        total_tasks=len(tasks),
        completed_tasks=sum(
            task_status in _TERMINAL_TASK_STATUSES for task_status in statuses
        ),
        counts=counts,
        findings=findings,
    )


@router.get("/{analysis_id}/tasks", response_model=list[ResearchTaskOut])
async def get_research_tasks(
    analysis_id: str,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[ResearchTaskOut]:
    await _require_analysis(session, analysis_id)
    rows = await session.scalars(
        select(ResearchTaskRecord)
        .where(ResearchTaskRecord.analysis_id == analysis_id)
        .order_by(ResearchTaskRecord.agent, ResearchTaskRecord.claim_id)
    )
    return [ResearchTaskOut.model_validate(row) for row in rows]


@router.get("/{analysis_id}/findings", response_model=list[ResearchFindingOut])
async def get_research_findings(
    analysis_id: str,
    session: Annotated[AsyncSession, Depends(get_session)],
    claim_id: Annotated[str | None, Query()] = None,
) -> list[ResearchFindingOut]:
    await _require_analysis(session, analysis_id)
    if claim_id is not None:
        claim = await session.scalar(
            select(ClaimRecord).where(
                ClaimRecord.analysis_id == analysis_id,
                ClaimRecord.claim_id == claim_id,
            )
        )
        if claim is None:
            raise HTTPException(status_code=404, detail="Claim not found")
    return await _list_findings(session, analysis_id, claim_id)


@router.get(
    "/{analysis_id}/claims/{claim_id}/evidence",
    response_model=list[ResearchFindingOut],
)
async def get_claim_evidence(
    analysis_id: str,
    claim_id: str,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[ResearchFindingOut]:
    await _require_analysis(session, analysis_id)
    claim = await session.scalar(
        select(ClaimRecord).where(
            ClaimRecord.analysis_id == analysis_id,
            ClaimRecord.claim_id == claim_id,
        )
    )
    if claim is None:
        raise HTTPException(status_code=404, detail="Claim not found")
    return await _list_findings(session, analysis_id, claim_id)


@router.get(
    "/{analysis_id}/findings/{finding_id}",
    response_model=ResearchFindingOut,
)
async def get_research_finding(
    analysis_id: str,
    finding_id: str,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ResearchFindingOut:
    await _require_analysis(session, analysis_id)
    finding = await session.scalar(
        select(ResearchFindingRecord).where(
            ResearchFindingRecord.analysis_id == analysis_id,
            ResearchFindingRecord.finding_id == finding_id,
        )
    )
    if finding is None:
        raise HTTPException(status_code=404, detail="Research finding not found")
    return ResearchFindingOut.model_validate(finding)
