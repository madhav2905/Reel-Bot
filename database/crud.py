from typing import Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import ReelRecord
from extractor.reel_extractor import ReelData
from summarizer.analysis_schema import AnalysisResult
from transcriber.whisper_service import TranscriptResult
from utils.logger import get_logger

logger = get_logger(__name__)

def _fit(value: str | None, max_chars: int) -> str:
    """Cut text to a column's length so an oversized value cannot fail the insert."""
    return (value or "")[:max_chars]

async def get_reel_by_shortcode(session: AsyncSession, shortcode: str) -> Optional[ReelRecord]:
    """Fetch a cached ReelRecord by its shortcode, or None on a cache miss."""
    result = await session.execute(
        select(ReelRecord).where(ReelRecord.shortcode == shortcode)
    )
    return result.scalar_one_or_none()

async def save_reel_record(
    session: AsyncSession,
    reel: ReelData,
    transcript: TranscriptResult,
    analysis: AnalysisResult,
    model_used: str
) -> ReelRecord:
    """
    Insert a new ReelRecord into the cache.
    If a concurrent request already inserted the same shortcode, safely fetch and return it.
    """
    record = ReelRecord(
        url=_fit(reel.url, 2048),
        shortcode=_fit(reel.shortcode, 32),
        uploader=_fit(reel.uploader, 255),
        caption=reel.caption or "",
        hashtags=list(reel.hashtags or []),
        transcript=transcript.text or "",
        transcript_language=_fit(transcript.language, 16) or "unknown",
        title=_fit(analysis.title, 200),
        summary=analysis.summary,
        detailed_summary=analysis.detailed_summary,
        key_takeaways=analysis.key_takeaways,
        tools_mentioned=analysis.tools_mentioned,
        category=_fit(analysis.category, 100),
        keywords=analysis.keywords,
        action_items=analysis.action_items,
        model_used=_fit(model_used, 100)
    )

    try:
        async with session.begin_nested():
            session.add(record)
    except IntegrityError:
        existing = await get_reel_by_shortcode(session, reel.shortcode)
        if existing is not None:
            logger.info(
                "Concurrent insert for shortcode=%s; returning existing record id=%s", existing.shortcode, existing.id)
            return existing
        raise

    logger.info("Reel saved: shortcode=%s id=%s", record.shortcode, record.id)
    return record

def record_to_analysis(record: ReelRecord) -> AnalysisResult:
    """Convert a cached ReelRecord row back into an AnalysisResult Pydantic model."""
    return AnalysisResult(
        title=record.title,
        summary=record.summary,
        detailed_summary=record.detailed_summary,
        key_takeaways=record.key_takeaways,
        tools_mentioned=record.tools_mentioned,
        category=record.category,
        keywords=record.keywords,
        action_items=record.action_items,
    )