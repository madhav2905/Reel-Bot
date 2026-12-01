import asyncio
import os
import time
from dataclasses import dataclass
from functools import lru_cache

from database.connection import get_session
from database.crud import get_reel_by_shortcode, record_to_analysis, save_reel_record
from extractor.reel_extractor import ExtractionError, ReelData, ReelExtractor, ReelUnavailableError, TransientExtractionError
from summarizer.analysis_schema import AnalysisResult
from summarizer.context_builder import build_context, has_analyzable_content
from summarizer.gemini_service import AnalysisError, GeminiAnalyzer, TransientAnalysisError
from transcriber.whisper_service import TranscriptResult, WhisperTranscriber
from utils.config import get_settings
from utils.logger import get_logger
from utils.validators import extract_reel_shortcode

logger = get_logger(__name__)
settings = get_settings()

PIPELINE_TIMEOUT_S = 300

class PipelineError(Exception):
    """A failure with a message that is safe to show to the user."""
    def __init__(self, message: str, kind: str = "internal"):
        super().__init__(message)
        self.kind = kind

@dataclass
class PipelineResult:
    url: str
    shortcode: str
    uploader: str
    analysis: AnalysisResult
    cached: bool = False

class ReelPipeline:
    """Reel URL in, validated analysis out. Shared by the API and the bot."""
    def __init__(self, extractor=None, transcriber=None, analyzer=None):
        self._extractor = extractor or ReelExtractor()
        self._transcriber = transcriber or WhisperTranscriber()
        self._analyzer = analyzer or GeminiAnalyzer()

    async def process(self, url: str) -> PipelineResult:
        started = time.perf_counter()

        shortcode = extract_reel_shortcode((url or "").strip())
        if not shortcode:
            raise PipelineError(
                "That doesn't look like an Instagram reel link. "
                "Send a link like https://www.instagram.com/reel/XXXXXXXXXXX/",
                kind="invalid_url"
            )

        cached = await self._lookup_cache(shortcode)
        if cached is not None:
            logger.info("Pipeline done: shortcode=%s cached=True time=%.1fs", shortcode, time.perf_counter() - started)
            return cached

        try:
            result = await asyncio.wait_for(self._run(shortcode), timeout=PIPELINE_TIMEOUT_S)
        except PipelineError:
            raise
        except asyncio.TimeoutError as e:
            logger.error("Pipeline timed out: shortcode=%s after %ss", shortcode, PIPELINE_TIMEOUT_S)
            raise PipelineError(
                "This reel took too long to process. Please try again.", kind="timeout"
            ) from e
        except Exception as e:
            logger.exception("Pipeline crashed: shortcode=%s", shortcode)
            raise PipelineError(
                "Something went wrong on my side. Please try again.", kind="internal"
            ) from e

        logger.info("Pipeline done: shortcode=%s cached=False time=%.1fs", shortcode, time.perf_counter() - started)
        return result

    async def _lookup_cache(self, shortcode: str) -> PipelineResult | None:
        """Cache check. If the database is unavailable, treat it as a miss."""
        try:
            async with get_session() as session:
                record = await get_reel_by_shortcode(session, shortcode)
                if record is None:
                    return None
                return PipelineResult(
                    shortcode=record.shortcode,
                    url=record.url,
                    uploader=record.uploader,
                    analysis=record_to_analysis(record),
                    cached=True
                )
        except Exception as e:
            logger.error("Cache lookup failed, processing normally: %s", str(e)[:200])
            return None

    async def _run(self, shortcode: str) -> PipelineResult:
        clean_url = f"https://www.instagram.com/reel/{shortcode}/"
        reel: ReelData | None = None
        try:
            reel = await self._extract(clean_url)
            transcript = await self._transcribe(reel)

            if not has_analyzable_content(reel, transcript):
                raise PipelineError("This reel has no caption or spoken words I can analyze.", kind="no_content")

            analysis = await self._analyze(build_context(reel, transcript))
            await self._save(reel, transcript, analysis)
            return PipelineResult(
                shortcode=reel.shortcode,
                url=reel.url,
                uploader=reel.uploader,
                analysis=analysis,
                cached=False
            )
        finally:
            self._cleanup(reel)

    async def _extract(self, url: str) -> ReelData:
        try:
            return await self._extractor.extract(url)
        except ReelUnavailableError as e:
            raise PipelineError(
                "I couldn't access that reel. It may be private, deleted or restricted.",
                kind="unavailable",
            ) from e
        except TransientExtractionError as e:
            raise PipelineError(
                "Instagram isn't responding right now. Please try again in a minute.", kind="busy"
            ) from e
        except ExtractionError as e:
            logger.error("Extraction failed: %s", str(e)[:200])
            raise PipelineError(
                "I couldn't download that reel. Please try again later.", kind="extraction_failed"
            ) from e

    async def _transcribe(self, reel: ReelData) -> TranscriptResult:
        if not reel.has_audio:
            return TranscriptResult(success=False, error="No audio available")
        return await self._transcriber.transcribe(reel.audio_path)

    async def _analyze(self, context: str) -> AnalysisResult:
        try:
            return await self._analyzer.analyze(context)
        except TransientAnalysisError as e:
            raise PipelineError(
                "The AI service is busy right now. Please try again in a minute.", kind="busy"
            ) from e
        except AnalysisError as e:
            logger.error("Analysis failed: %s", str(e)[:200])
            raise PipelineError(
                "I couldn't generate a summary for this reel.", kind="analysis_failed"
            ) from e

    async def _save(self, reel: ReelData, transcript: TranscriptResult, analysis: AnalysisResult) -> None:
        """Save to the cache. A failed save must not throw away a good analysis."""
        try:
            async with get_session() as session:
                await save_reel_record(session, reel, transcript, analysis, settings.GEMINI_MODEL)
        except Exception as e:
            logger.error("Could not save reel %s to the cache: %s", reel.shortcode, str(e)[:200])

    @staticmethod
    def _cleanup(reel: ReelData | None) -> None:
        """Delete the temporary mp3, whatever happened."""
        path = getattr(reel, "audio_path", None)
        if path and os.path.exists(path):
            try:
                os.remove(path)
            except OSError as e:
                logger.warning("Could not delete %s: %s", path, e)

@lru_cache
def get_pipeline() -> ReelPipeline:
    """One shared pipeline (so Whisper loads once) for the API and the bot."""
    return ReelPipeline()