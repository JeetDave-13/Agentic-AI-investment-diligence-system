from contextlib import asynccontextmanager
import logging

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api import analyses, claims, events, research
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.connection import dispose_database, get_session, init_database
from app.schemas.common import HealthOut

settings = get_settings()
configure_logging(settings.log_level)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    await init_database()
    try:
        yield
    finally:
        await dispose_database()


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    debug=settings.debug,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(analyses.router)
app.include_router(analyses.analysis_router)
app.include_router(claims.router)
app.include_router(events.router)
app.include_router(research.router)


@app.get("/", tags=["system"])
def root() -> dict[str, str]:
    return {"name": settings.app_name, "status": "ok"}


@app.get("/api/health", response_model=HealthOut, tags=["system"])
async def health(session=Depends(get_session)) -> HealthOut:
    await session.execute(text("SELECT 1"))
    return HealthOut(status="ok", environment=settings.app_env)


@app.exception_handler(Exception)
async def internal_server_error(_: Request, exc: Exception) -> JSONResponse:
    logger.error("Unhandled API error", exc_info=(type(exc), exc, exc.__traceback__))
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error."},
    )
