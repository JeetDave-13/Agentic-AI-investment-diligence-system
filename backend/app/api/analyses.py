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
    PitchDocument,
    ResearchFindingRecord,
    ResearchTaskRecord,
)
from app.schemas.common import AnalysisAccepted, AnalysisOut
from app.services.analysis_runner import execute_analysis, execute_research_rerun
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
