"""Analysis history endpoints and asynchronous deck-analysis submission."""

import logging
import io
import uuid
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.database.connection import get_session
from app.database.models import (
    Analysis,
    AnalysisEvent,
    AnalysisRun,
    ClaimRecord,
    ConsistencyFindingRecord,
    ConsistencyRunRecord,
    PitchDocument,
    ResearchFindingRecord,
    ResearchTaskRecord,
    VerificationResultRecord,
)
from app.schemas.common import AnalysisAccepted, AnalysisOut
from app.schemas.consistency import (
    ConsistencyFinding,
    ConsistencyResponse,
    ConsistencyRunSummary,
    RedFlagsResponse,
)
from app.schemas.research import TERMINAL_RESEARCH_TASK_STATUSES
from app.schemas.verification import (
    VerificationAccepted,
    VerificationCheckTrace,
    VerificationClaimOut,
    VerificationResponse,
    VerificationSummary,
)
from app.services.analysis_runner import (
    execute_analysis,
    execute_research_rerun,
    execute_verification,
)
from app.services.event_broker import event_broker

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/analyses", tags=["analyses"])
analysis_router = APIRouter(tags=["analysis"])

ALLOWED_EXTENSIONS = {".pdf", ".pptx"}
# Magic bytes: PDF starts with %PDF, PPTX is a ZIP container (PK).
MAGIC = {".pdf": b"%PDF", ".pptx": b"PK"}


@router.get("", response_model=list[AnalysisOut])
async def list_analyses(session: AsyncSession = Depends(get_session)) -> list[Analysis]:
    stmt = select(Analysis).order_by(Analysis.created_at.desc())
    result = await session.scalars(stmt)
    return list(result)


@router.get("/{analysis_id}", response_model=AnalysisOut)
async def get_analysis(
    analysis_id: str,
    session: AsyncSession = Depends(get_session),
) -> Analysis:
    analysis = await session.get(Analysis, analysis_id)
    if analysis is None:
        raise HTTPException(status_code=404, detail="Analysis not found")
    return analysis


@router.post("/{analysis_id}/rerun", response_model=AnalysisAccepted, status_code=202)
async def rerun_analysis(
    analysis_id: str,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
) -> AnalysisAccepted:
    analysis = await session.get(AnalysisRun, analysis_id)
    if analysis is None:
        raise HTTPException(status_code=404, detail="Analysis not found")
    if analysis.status != "failed":
        raise HTTPException(
            status_code=409,
            detail="Only failed analyses can be run again.",
        )
    document_path = Path(analysis.stored_path)
    if not document_path.is_file():
        raise HTTPException(
            status_code=409,
            detail="The uploaded document is no longer available.",
        )

    transition = await session.execute(
        update(AnalysisRun)
        .where(
            AnalysisRun.id == analysis_id,
            AnalysisRun.status == "failed",
        )
        .values(status="queued", claim_count=None)
    )
    if transition.rowcount != 1:
        await session.rollback()
        raise HTTPException(
            status_code=409,
            detail="Only failed analyses can be run again.",
        )
    await session.execute(
        delete(ResearchFindingRecord).where(
            ResearchFindingRecord.analysis_id == analysis_id
        )
    )
    await session.execute(
        delete(ConsistencyFindingRecord).where(
            ConsistencyFindingRecord.analysis_id == analysis_id
        )
    )
    await session.execute(
        delete(ConsistencyRunRecord).where(
            ConsistencyRunRecord.analysis_id == analysis_id
        )
    )
    await session.execute(
        delete(ResearchTaskRecord).where(
            ResearchTaskRecord.analysis_id == analysis_id
        )
    )
    await session.execute(
        delete(ClaimRecord).where(ClaimRecord.analysis_id == analysis_id)
    )
    await session.execute(
        delete(AnalysisEvent).where(AnalysisEvent.analysis_id == analysis_id)
    )
    await session.commit()
    await event_broker.clear(analysis_id)
    background_tasks.add_task(execute_analysis, analysis_id, str(document_path))
    return AnalysisAccepted(analysis_id=analysis_id, status="queued")


@router.post("/{analysis_id}/research", response_model=AnalysisAccepted, status_code=202)
async def rerun_research(
    analysis_id: str,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
) -> AnalysisAccepted:
    analysis = await session.get(AnalysisRun, analysis_id)
    if analysis is None:
        raise HTTPException(status_code=404, detail="Analysis not found")
    if analysis.status == "running" or analysis.status == "queued":
        raise HTTPException(status_code=409, detail="Research is already running.")

    running_task = await session.scalar(
        select(ResearchTaskRecord.id).where(
            ResearchTaskRecord.analysis_id == analysis_id,
            ResearchTaskRecord.status.in_(("queued", "running")),
        )
    )
    if running_task is not None:
        raise HTTPException(status_code=409, detail="Research is already running.")

    claim_count = await session.scalar(
        select(func.count()).select_from(ClaimRecord).where(
            ClaimRecord.analysis_id == analysis_id
        )
    )
    if not claim_count:
        raise HTTPException(status_code=422, detail="No claims are available for research.")

    transition = await session.execute(
        update(AnalysisRun)
        .where(
            AnalysisRun.id == analysis_id,
            AnalysisRun.status.notin_(("running", "queued")),
        )
        .values(status="running")
    )
    if transition.rowcount != 1:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Research is already running.")

    await session.execute(
        delete(ResearchFindingRecord).where(
            ResearchFindingRecord.analysis_id == analysis_id
        )
    )
    await session.execute(
        delete(VerificationResultRecord).where(
            VerificationResultRecord.analysis_id == analysis_id
        )
    )
    await session.execute(
        delete(ConsistencyFindingRecord).where(
            ConsistencyFindingRecord.analysis_id == analysis_id
        )
    )
    await session.execute(
        delete(ConsistencyRunRecord).where(
            ConsistencyRunRecord.analysis_id == analysis_id
        )
    )
    await session.execute(
        update(ClaimRecord)
        .where(ClaimRecord.analysis_id == analysis_id)
        .values(status=None, confidence=None, verification_error=None)
    )
    await session.execute(
        delete(ResearchTaskRecord).where(
            ResearchTaskRecord.analysis_id == analysis_id
        )
    )
    await session.execute(
        delete(AnalysisEvent).where(AnalysisEvent.analysis_id == analysis_id)
    )
    await session.commit()
    await event_broker.clear(analysis_id)
    background_tasks.add_task(execute_research_rerun, analysis_id)
    return AnalysisAccepted(analysis_id=analysis_id, status="queued")


@router.get(
    "/{analysis_id}/consistency",
    response_model=ConsistencyResponse,
)
async def get_consistency(
    analysis_id: str,
    session: AsyncSession = Depends(get_session),
) -> ConsistencyResponse:
    analysis = await session.get(AnalysisRun, analysis_id)
    if analysis is None:
        raise HTTPException(status_code=404, detail="Analysis not found")
    run = await session.scalar(
        select(ConsistencyRunRecord).where(
            ConsistencyRunRecord.analysis_id == analysis_id
        )
    )
    records = list(
        await session.scalars(
            select(ConsistencyFindingRecord)
            .where(ConsistencyFindingRecord.analysis_id == analysis_id)
            .order_by(ConsistencyFindingRecord.created_at, ConsistencyFindingRecord.finding_id)
        )
    )
    return ConsistencyResponse(
        analysis_id=analysis_id,
        run=(
            ConsistencyRunSummary.model_validate(
                {
                    "status": run.status,
                    "started_at": run.started_at,
                    "finished_at": run.finished_at,
                    **(run.summary or {}),
                    "error_message": run.error_message,
                }
            )
            if run is not None
            else ConsistencyRunSummary(status="not_started")
        ),
        findings=[
            ConsistencyFinding.model_validate(
                {
                    "finding_id": record.finding_id,
                    "rule_id": record.rule_id,
                    "is_red_flag": record.is_red_flag,
                    "kind": record.kind,
                    "assessment_status": record.assessment_status,
                    "category": record.category,
                    "severity": record.severity,
                    "title": record.title,
                    "description": record.description,
                    "related_claim_ids": record.related_claim_ids,
                    "related_verification_result_ids": record.related_verification_result_ids,
                    "supporting_finding_ids": record.supporting_finding_ids,
                    "evidence_ids": record.evidence_ids,
                    "slide_numbers": record.slide_numbers,
                    "quoted_text": record.quoted_text,
                    "evidence_references": record.evidence_references,
                    "why_it_matters": record.why_it_matters,
                    "confidence": record.confidence,
                    "recommended_human_review_action": record.recommended_human_review_action,
                }
            )
            for record in records
        ],
    )


@router.get(
    "/{analysis_id}/red-flags",
    response_model=RedFlagsResponse,
)
async def get_red_flags(
    analysis_id: str,
    session: AsyncSession = Depends(get_session),
) -> RedFlagsResponse:
    response = await get_consistency(analysis_id, session)
    return RedFlagsResponse(
        analysis_id=analysis_id,
        run=response.run,
        red_flags=[
            finding for finding in response.findings if finding.is_red_flag
        ],
    )


@router.post(
    "/{analysis_id}/verify",
    response_model=VerificationAccepted,
    status_code=202,
)
async def verify_analysis(
    analysis_id: str,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
) -> VerificationAccepted:
    analysis = await session.get(AnalysisRun, analysis_id)
    if analysis is None:
        raise HTTPException(status_code=404, detail="Analysis not found")
    if analysis.status in {"running", "queued"}:
        raise HTTPException(status_code=409, detail="Analysis is already running.")

    claims = list(
        await session.scalars(
            select(ClaimRecord)
            .where(ClaimRecord.analysis_id == analysis_id)
            .order_by(ClaimRecord.slide_number, ClaimRecord.claim_id)
        )
    )
    if not claims:
        raise HTTPException(status_code=422, detail="No claims are available to verify.")

    tasks = list(
        await session.scalars(
            select(ResearchTaskRecord).where(
                ResearchTaskRecord.analysis_id == analysis_id
            )
        )
    )
    task_counts: dict[str, int] = {}
    for task in tasks:
        task_counts[task.claim_id] = task_counts.get(task.claim_id, 0) + 1
        if task.status not in TERMINAL_RESEARCH_TASK_STATUSES:
            raise HTTPException(
                status_code=409,
                detail="Research must finish for every claim before verification.",
            )
    if any(task_counts.get(claim.claim_id) != 1 for claim in claims):
        raise HTTPException(
            status_code=409,
            detail="Research must finish for every claim before verification.",
        )

    transition = await session.execute(
        update(AnalysisRun)
        .where(
            AnalysisRun.id == analysis_id,
            AnalysisRun.status == analysis.status,
            AnalysisRun.status.notin_(("running", "queued")),
        )
        .values(status="running")
    )
    if transition.rowcount != 1:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Verification is already running.")

    await session.execute(
        delete(VerificationResultRecord).where(
            VerificationResultRecord.analysis_id == analysis_id
        )
    )
    await session.execute(
        delete(ConsistencyFindingRecord).where(
            ConsistencyFindingRecord.analysis_id == analysis_id
        )
    )
    await session.execute(
        delete(ConsistencyRunRecord).where(
            ConsistencyRunRecord.analysis_id == analysis_id
        )
    )
    await session.execute(
        update(ClaimRecord)
        .where(ClaimRecord.analysis_id == analysis_id)
        .values(status=None, confidence=None, verification_error=None)
    )
    await session.execute(
        delete(AnalysisEvent).where(AnalysisEvent.analysis_id == analysis_id)
    )
    await session.commit()
    await event_broker.clear(analysis_id)
    background_tasks.add_task(execute_verification, analysis_id)
    return VerificationAccepted(analysis_id=analysis_id, status="running")


@router.get(
    "/{analysis_id}/verification",
    response_model=VerificationResponse,
)
async def get_verification(
    analysis_id: str,
    session: AsyncSession = Depends(get_session),
) -> VerificationResponse:
    analysis = await session.get(AnalysisRun, analysis_id)
    if analysis is None:
        raise HTTPException(status_code=404, detail="Analysis not found")

    claims = list(
        await session.scalars(
            select(ClaimRecord)
            .where(ClaimRecord.analysis_id == analysis_id)
            .order_by(ClaimRecord.slide_number, ClaimRecord.claim_id)
        )
    )
    results = list(
        await session.scalars(
            select(VerificationResultRecord).where(
                VerificationResultRecord.analysis_id == analysis_id
            )
        )
    )
    result_by_claim = {record.claim_id: record for record in results}
    by_status = {
        status: sum(claim.status == status for claim in claims)
        for status in ("supported", "contradicted", "unverifiable", "needs_review")
    }
    verified = sum(claim.status is not None for claim in claims)
    failed = sum(claim.verification_error is not None for claim in claims)
    pending = max(0, len(claims) - verified - failed)

    if not claims:
        run_status = "skipped"
    elif analysis.status == "running":
        run_status = "running"
    elif verified == len(claims):
        run_status = "completed"
    elif verified and verified + failed == len(claims):
        run_status = "partial"
    elif failed == len(claims):
        run_status = "failed"
    elif verified == 0 and failed == 0:
        run_status = "not_started"
    else:
        run_status = "incomplete"

    response_claims = []
    for claim in claims:
        record = result_by_claim.get(claim.claim_id)
        check_trace = (
            VerificationCheckTrace.model_validate(record.check_trace)
            if record is not None
            else None
        )
        response_claims.append(
            VerificationClaimOut(
                claim_id=claim.claim_id,
                status=claim.status,
                confidence=claim.confidence,
                rationale=record.rationale if record is not None else None,
                evidence_ids=record.evidence_ids if record is not None else [],
                limitations=record.limitations if record is not None else [],
                verdict_source=record.verdict_source if record is not None else None,
                needs_human_review_reason=(
                    record.needs_human_review_reason if record is not None else None
                ),
                critic_output=check_trace.critic_output if check_trace else None,
                check_trace=check_trace,
                verification_error=claim.verification_error,
            )
        )
    return VerificationResponse(
        analysis_id=analysis_id,
        summary=VerificationSummary(
            status=run_status,
            total_claims=len(claims),
            verified=verified,
            failed=failed,
            pending=pending,
            skipped=0,
            by_status=by_status,
        ),
        claims=response_claims,
    )


@router.post("", response_model=AnalysisOut, status_code=201)
async def create_analysis(
    background_tasks: BackgroundTasks,
    company_name: str = Form(..., min_length=1, max_length=200),
    context: str | None = Form(None, max_length=4000),
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_session),
) -> Analysis:
    settings = get_settings()
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=422, detail="Only PDF and PPTX files are accepted.")

    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=413, detail=f"File exceeds the {settings.max_upload_mb} MB limit."
        )
    if not data.startswith(MAGIC[suffix]):
        raise HTTPException(status_code=422, detail="File content does not match its extension.")

    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    stored = upload_dir / f"{uuid.uuid4()}{suffix}"
    stored.write_bytes(data)

    analysis = Analysis(
        company_name=company_name.strip(),
        context=(context or "").strip() or None,
        filename=Path(file.filename or "deck").name,
        stored_path=str(stored),
        status="queued",
    )
    session.add(analysis)
    await session.flush()
    session.add(
        PitchDocument(
            filename=analysis.filename,
            file_path=analysis.stored_path,
            analysis_id=analysis.id,
        )
    )
    await session.commit()
    await session.refresh(analysis)
    background_tasks.add_task(execute_analysis, analysis.id, analysis.stored_path)
    logger.info("Created analysis %s (%s bytes)", analysis.id, len(data))
    return analysis


def _validate_uploaded_content(suffix: str, data: bytes) -> None:
    if suffix == ".pdf":
        if b"%PDF-" not in data[:1024]:
            raise HTTPException(status_code=400, detail="File content is not a valid PDF.")
        return

    try:
        with ZipFile(io.BytesIO(data)) as archive:
            names = set(archive.namelist())
    except BadZipFile as exc:
        raise HTTPException(status_code=400, detail="File content is not a valid PPTX.") from exc

    if not {"[Content_Types].xml", "ppt/presentation.xml"} <= names:
        raise HTTPException(status_code=400, detail="File content is not a valid PPTX.")


@analysis_router.post(
    "/analysis",
    response_model=AnalysisAccepted,
    status_code=202,
)
async def upload_analysis(
    background_tasks: BackgroundTasks,
    file: UploadFile | None = File(None),
    company_name: str | None = Form(None),
    session: AsyncSession = Depends(get_session),
) -> AnalysisAccepted:
    if file is None:
        raise HTTPException(status_code=400, detail="A PDF or PPTX file is required.")

    original_name = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not original_name or original_name in {".", ".."}:
        raise HTTPException(status_code=400, detail="A valid filename is required.")
    suffix = Path(original_name).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=415, detail="Only PDF and PPTX files are supported.")

    settings = get_settings()
    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds the {settings.max_upload_mb} MB limit.",
        )
    if not data:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    _validate_uploaded_content(suffix, data)

    requested_company = company_name.strip() if company_name is not None else ""
    if company_name is not None and not requested_company:
        raise HTTPException(status_code=400, detail="Company name cannot be blank.")
    if len(requested_company) > 200:
        raise HTTPException(status_code=400, detail="Company name cannot exceed 200 characters.")
    company = requested_company or Path(original_name).stem[:200] or "Unknown company"

    upload_dir = Path(settings.upload_dir).expanduser().resolve()
    try:
        upload_dir.mkdir(parents=True, exist_ok=True)
        stored = upload_dir / f"{uuid.uuid4().hex}{suffix}"
        with stored.open("xb") as destination:
            destination.write(data)
    except OSError as exc:
        logger.exception("Could not save uploaded analysis document")
        raise HTTPException(
            status_code=500,
            detail="Could not save the uploaded document.",
        ) from exc

    try:
        analysis = AnalysisRun(
            company_name=company,
            context=None,
            filename=original_name,
            stored_path=str(stored),
            status="queued",
        )
        session.add(analysis)
        await session.flush()
        session.add(
            PitchDocument(
                filename=original_name,
                file_path=str(stored),
                analysis_id=analysis.id,
            )
        )
        await session.commit()
        analysis_id = analysis.id
    except SQLAlchemyError as exc:
        await session.rollback()
        stored.unlink(missing_ok=True)
        logger.exception("Could not create analysis record")
        raise HTTPException(
            status_code=500,
            detail="Could not create the analysis.",
        ) from exc
    except Exception:
        await session.rollback()
        stored.unlink(missing_ok=True)
        raise

    background_tasks.add_task(execute_analysis, analysis_id, str(stored))
    logger.info("Queued analysis %s (%s bytes)", analysis_id, len(data))
    return AnalysisAccepted(analysis_id=analysis_id, status="queued")
