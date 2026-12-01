import os
import re
import yt_dlp
import asyncio
import glob
import uuid
from dataclasses import dataclass, field
from typing import Optional
from tenacity import Retrying, retry_if_exception_type, stop_after_attempt, wait_exponential

from utils.config import get_settings
from utils.logger import get_logger
from utils.validators import extract_reel_shortcode, normalize_url

logger = get_logger(__name__)
settings = get_settings()

@dataclass
class ReelData:
    url: str
    shortcode: str
    title: str = ""
    caption: str = ""
    uploader: str = ""
    uploader_id: str = ""
    duration: float = 0.0
    view_count: int = 0
    like_count: int = 0
    comment_count: int = 0
    timestamp: Optional[int] = None
    hashtags: list[str] = field(default_factory=list)
    thumbnail_url: Optional[str] = None
    audio_path: Optional[str] = None
    platform: str = "instagram"

    @property
    def has_audio(self) -> bool:
        return bool(self.audio_path) and os.path.exists(self.audio_path)

HASHTAG_PATTERN = re.compile(r"#(\w+)")

def extract_hashtags(text: str) -> list[str]:
    """
    Extract hashtags from caption/description text.
    Returns a list of hashtag strings (without the # symbol).
    """
    if not text:
        return []

    tags: list[str] = []
    seen: set[str] = set()
    for tag in HASHTAG_PATTERN.findall(text):
        tag = tag.lower()
        if tag not in seen:
            seen.add(tag)
            tags.append(tag)
    return tags


class ExtractionError(Exception):
    """Base error for reel extraction failures."""


class ReelUnavailableError(ExtractionError):
    """Permanent: private, deleted, login-required. Do not retry."""


class TransientExtractionError(ExtractionError):
    """Temporary: network or server hiccup. Safe to retry."""


def _to_int(value) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0

def _to_float(value) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0

_TRANSIENT_MARKERS = (
    "timed out",
    "connection reset",
    "connection aborted",
    "connection refused",
    "remote end closed",
    "temporary failure in name resolution",
    "network is unreachable",
    "http error 429",
    "http error 5",
    "too many requests",
)

_UNAVAILABLE_MARKERS = (
    "login required",
    "private",
    "empty media response",
    "not available",
    "unavailable",
    "does not exist",
    "has been removed",
)

def _classify_error(exc: Exception) -> ExtractionError:
    """Turn a raw yt-dlp error into one of our error types."""
    text = str(exc).lower()
    if any(m in text for m in _TRANSIENT_MARKERS):
        return TransientExtractionError("Temporary error while fetching reel")
    if any(m in text for m in _UNAVAILABLE_MARKERS):
        return ReelUnavailableError("Reel is unavailable")
    return ExtractionError("Could not fetch reel")

class _YDLLogger:
    """Routes yt-dlp's output through our own logger."""
    def debug(self, msg):
        logger.debug(msg)

    def info(self, msg):
        logger.debug(msg)

    def warning(self, msg):
        logger.warning(msg)

    def error(self, msg):
        logger.debug(msg)

class ReelExtractor:
    """
    Extracts metadata and audio from Instagram Reels using yt-dlp.
    Validates reel URLs, retrieves metadata, downloads the audio track, and converts the extracted information into structured ReelData objects.
    """
    def __init__(self):
        os.makedirs(settings.DOWNLOAD_DIR, exist_ok=True)

    def _base_options(self) -> dict:
        options = {
            "quiet": True,
            "no_warnings": True,
            "socket_timeout": 30,
            "logger": _YDLLogger()
        }
        if settings.COOKIE_FILE and os.path.exists(settings.COOKIE_FILE):
            options["cookiefile"] = settings.COOKIE_FILE
        return options

    def _fetch_info(self, url: str) -> dict:
        options = self._base_options()
        options["skip_download"] = True
        with yt_dlp.YoutubeDL(options) as ydl:
            return ydl.extract_info(url, download=False) or {}

    def _with_retry(self, func, *args):
        """Run func, classify failures, retry only transient ones (3 attempts)."""

        def attempt():
            try:
                return func(*args)
            except ExtractionError:
                raise
            except Exception as e:
                raise _classify_error(e) from e

        retrying = Retrying(
            retry=retry_if_exception_type(TransientExtractionError),
            stop=stop_after_attempt(3),
            wait=wait_exponential(multiplier=1, min=1, max=8),
            before_sleep=lambda rs: logger.warning(
                "Transient error, retrying (attempt %d failed)", rs.attempt_number
            ),
            reraise=True,
        )
        return retrying(attempt)

    def _build_reel_data(self, shortcode: str, url: str, info: dict) -> ReelData:
        caption = info.get("description") or ""
        return ReelData(
            url=url,
            shortcode=shortcode,
            title=info.get("title") or "",
            caption=caption,
            uploader=info.get("uploader") or info.get("channel") or "",
            uploader_id=info.get("uploader_id") or info.get("channel_id") or "",
            duration=_to_float(info.get("duration")),
            view_count=_to_int(info.get("view_count")),
            like_count=_to_int(info.get("like_count")),
            comment_count=_to_int(info.get("comment_count")),
            timestamp=info.get("timestamp"),
            hashtags=extract_hashtags(caption),
            thumbnail_url=info.get("thumbnail")
        )

    def get_metadata(self, url: str) -> ReelData:
        clean_url = normalize_url(url)
        if not clean_url:
            raise ExtractionError("Not a valid Instagram reel URL")
        shortcode = extract_reel_shortcode(clean_url)

        try:
            info = self._with_retry(self._fetch_info, clean_url)
        except ExtractionError as e:
            logger.error(
                "Metadata fetch failed for %s (%s): %s",
                shortcode, type(e).__name__, str(e.__cause__)[:300],
            )
            raise

        data = self._build_reel_data(shortcode, clean_url, info)
        logger.info(
            "Metadata fetched: shortcode=%s uploader=%s duration=%.0fs hashtags=%d",
            shortcode, data.uploader, data.duration, len(data.hashtags),
        )
        return data

    def _remove_partials(self, base: str) -> None:
        for path in glob.glob(os.path.join(settings.DOWNLOAD_DIR, base + ".*")):
            try:
                os.remove(path)
            except OSError:
                pass

    def _download_audio(self, url: str, shortcode: str) -> str:
        base = f"{shortcode}_{uuid.uuid4().hex[:8]}"
        options = self._base_options()
        options.update({
            "format": "bestaudio/best",
            "outtmpl": os.path.join(settings.DOWNLOAD_DIR, base + ".%(ext)s"),
            "postprocessors": [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "128",
                }
            ],
        })

        try:
            with yt_dlp.YoutubeDL(options) as ydl:
                ydl.download([url])

            audio_path = os.path.join(settings.DOWNLOAD_DIR, base + ".mp3")
            if not os.path.exists(audio_path):
                raise FileNotFoundError(f"Expected audio file not found: {audio_path}")
            return audio_path
        except Exception:
            self._remove_partials(base)
            raise

    def _extract_sync(self, url: str) -> ReelData:
        data = self.get_metadata(url)
        try:
            data.audio_path = self._with_retry(
                self._download_audio, data.url, data.shortcode
            )
            logger.info("Audio downloaded: %s", data.audio_path)
        except Exception as e:
            logger.warning(
                "Audio download failed for %s, continuing without audio: %s",
                data.shortcode, str(e.__cause__ or e)[:300],
            )
        return data

    async def extract(self, url: str) -> ReelData:
        """Async entry point: metadata + audio, run in a worker thread."""
        return await asyncio.to_thread(self._extract_sync, url)