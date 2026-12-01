from fastapi import APIRouter, Depends, Path
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from api.schemas import AnalyzeRequest, AnalyzeResponse, ErrorResponse
from database.connection import get_session
from database.crud import get_reel_by_shortcode, record_to_analysis
from pipeline.orchestrator import PipelineError, ReelPipeline, get_pipeline
from utils.logger import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/api/reels", tags=["Reels"])

_STATUS_BY_KIND = {
    "invalid_url": 400,
    "unavailable": 404,
    "no_content": 422,
    "busy": 503,
    "timeout": 504,
    "analysis_failed": 502,
    "extraction_failed": 502,
    "internal": 500
}

def _error(status: int, detail: str, kind: str) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content=ErrorResponse(detail=detail, kind=kind).model_dump()
    )

@router.post(
    "/analyze",
    response_model=AnalyzeResponse,
    responses={
        400: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
        502: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
        504: {"model": ErrorResponse}
    }
)
async def analyze_reel(payload: AnalyzeRequest, pipeline: ReelPipeline = Depends(get_pipeline)):
    """Process an Instagram Reel and return its analysis."""
    logger.info("API reel request: url=%s", payload.url)

    try:
        result = await pipeline.process(payload.url)
    except PipelineError as exc:
        http_status = _STATUS_BY_KIND.get(exc.kind, 500)
        logger.warning("API reel processing failed: kind=%s", exc.kind)
        return _error(http_status, str(exc), exc.kind)
    except Exception:
        logger.exception("Unexpected error in Reel analysis API")
        return _error(500, "Something went wrong on our side. Please try again.", "internal")

    return AnalyzeResponse.build(
        shortcode=result.shortcode,
        url=result.url,
        uploader=result.uploader or None,
        cached=result.cached,
        analysis=result.analysis
    )

@router.get(
    "/{shortcode}",
    response_model=AnalyzeResponse,
    responses={
        404: {"model": ErrorResponse},
        503: {"model": ErrorResponse}
    }
)
async def get_reel(shortcode: str = Path(..., pattern=r"^[A-Za-z0-9_-]{5,32}$")):
    """Fetch a previously analyzed reel from the database."""
    try:
        async with get_session() as session:
            record = await get_reel_by_shortcode(session, shortcode)
    except SQLAlchemyError:
        logger.exception("DB error in /api/reels/%s", shortcode)
        return _error(503, "Database is temporarily unavailable.", "busy")

    if record is None:
        return _error(404, "No analysis stored for that reel.", "not_found")

    return AnalyzeResponse.build(
        shortcode=record.shortcode,
        url=record.url,
        uploader=record.uploader or None,
        cached=True,
        analysis=record_to_analysis(record)
    )