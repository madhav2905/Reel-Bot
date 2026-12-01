import time

import httpx
from google import genai
from google.genai import errors, types
from pydantic import ValidationError
from tenacity import AsyncRetrying, RetryCallState, stop_after_attempt, wait_exponential

from summarizer.analysis_schema import AnalysisResult
from summarizer.prompts import SYSTEM_PROMPT, build_user_prompt
from utils.config import get_settings
from utils.logger import get_logger

logger = get_logger(__name__)
settings = get_settings()

REQUEST_TIMEOUT_MS = 60_000 # SDK timeout is in milliseconds
TEMPERATURE = 0.3
MAX_ATTEMPTS = 3

_TRANSIENT_CODES = {429, 500, 502, 503, 504}
_BLOCKED_MARKERS = ("SAFETY", "PROHIBITED", "BLOCKLIST", "SPII", "RECITATION")

class AnalysisError(Exception):
    """Raised when Gemini reel analysis fails."""

class TransientAnalysisError(AnalysisError):
    """Temporary trouble (overload, rate limit, timeout). Safe to retry."""

class InvalidAnalysisError(AnalysisError):
    """Gemini answered, but the output was empty or invalid. Worth one retry."""

def _classify_error(exc: Exception) -> AnalysisError:
    """Turn an SDK/network exception into one of our error types."""
    if isinstance(exc, errors.APIError):
        code = getattr(exc, "code", None)
        message = f"Gemini API error {code}: {str(exc)[:200]}"

        if code in _TRANSIENT_CODES:
            return TransientAnalysisError(message)
        return AnalysisError(message)

    if isinstance(exc, (httpx.TransportError, TimeoutError, ConnectionError)):
        return TransientAnalysisError(f"Gemini connection problem: {type(exc).__name__}")

    return AnalysisError(f"Unexpected Gemini error: {type(exc).__name__}: {str(exc)[:200]}")

def _should_retry(state: RetryCallState) -> bool:
    exc = state.outcome.exception()

    if isinstance(exc, TransientAnalysisError):
        return True

    if isinstance(exc, InvalidAnalysisError):
        return state.attempt_number < 2
    
    return False

class GeminiAnalyzer:
    """Analyzes reel context using Gemini and returns a validated AnalysisResult."""
    def __init__(self):
        self._model = settings.GEMINI_MODEL
        self._client = genai.Client(api_key=settings.GEMINI_API_KEY)
        self._config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            response_mime_type="application/json",
            response_schema=AnalysisResult,
            temperature=TEMPERATURE,
            http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_MS)
        )
        logger.info("GeminiAnalyzer initialized (model=%s)", self._model)

    async def analyze(self, context: str) -> AnalysisResult:
        prompt = build_user_prompt(context)
        return await self._call_with_retry(self._model, prompt)

    async def _call_with_retry(self, model: str, prompt: str) -> AnalysisResult:
        retrying = AsyncRetrying(
            retry=_should_retry,
            stop=stop_after_attempt(MAX_ATTEMPTS),
            wait=wait_exponential(multiplier=1, min=1, max=8),
            before_sleep=lambda s: logger.warning("Gemini attempt %d on %s failed: %s. Retrying...", s.attempt_number, model, s.outcome.exception()),
            reraise=True
        )
        async for attempt in retrying:
            with attempt:
                return await self._call_once(model, prompt)

    async def _call_once(self, model: str, prompt: str) -> AnalysisResult:
        started = time.perf_counter()
        try:
            response = await self._client.aio.models.generate_content(
                model=model,
                contents=prompt,
                config=self._config
            )
        except Exception as e:
            raise _classify_error(e) from e

        self._log_usage(model, response, time.perf_counter() - started)

        text = (response.text or "").strip()
        if not text:
            reason = self._finish_reason(response)
            if any(marker in reason.upper() for marker in _BLOCKED_MARKERS):
                raise AnalysisError(f"Gemini declined to answer (finish_reason={reason})")
            raise InvalidAnalysisError(f"Gemini returned an empty response (finish_reason={reason})")

        try:
            return AnalysisResult.model_validate_json(text)
        except ValidationError as e:
            raise InvalidAnalysisError(f"Gemini returned invalid output ({e.error_count()} validation errors)") from e

    @staticmethod
    def _finish_reason(response) -> str:
        try:
            return str(response.candidates[0].finish_reason)
        except Exception:
            return "unknown"

    @staticmethod
    def _log_usage(model: str, response, elapsed: float) -> None:
        usage = getattr(response, "usage_metadata", None)

        logger.info(
            "Gemini call done: model=%s time=%.1fs prompt_tokens=%s output_tokens=%s thoughts=%s",
            model,
            elapsed,
            getattr(usage, "prompt_token_count", "?"),
            getattr(usage, "candidates_token_count", "?"),
            getattr(usage, "thoughts_token_count", "?")
        )