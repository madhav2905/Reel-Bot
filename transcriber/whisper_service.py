import asyncio
import os
import threading
from dataclasses import dataclass, field
from typing import Optional

from utils.config import get_settings
from utils.logger import get_logger

logger = get_logger(__name__)
settings = get_settings()

@dataclass
class TranscriptResult:
    text: str = ""
    language: str = "unknown"
    duration: float = 0.0
    segments: list[dict] = field(default_factory=list)
    success: bool = True
    error: Optional[str] = None

    @property
    def is_empty(self) -> bool:
        return not self.text.strip()

class WhisperTranscriber:
    """
    Speech-to-text audio transcription using OpenAI Whisper model.
    """
    def __init__(self):
        self._model = None
        self._model_name = settings.WHISPER_MODEL
        self._lock = threading.Lock()  # One transcription at a time
        logger.info("WhisperTranscriber initialized (model=%s)", self._model_name)

    def _load_model(self):
        """
        Lazy load the Whisper model into memory only when needed.
        Called on first transcription request, subsequent calls return the cached model.
        """
        if self._model is None:
            import whisper

            logger.info("Loading Whisper model '%s'...", self._model_name)
            self._model = whisper.load_model(self._model_name)
            logger.info("Whisper model '%s' loaded", self._model_name)
        return self._model

    def _transcribe_sync(self, audio_path: str) -> TranscriptResult:
        """
        Synchronously transcribe an audio file.
        Args:
            audio_path: Path to the audio file.
        Returns:
            TranscriptResult with transcription details.
        """
        if not audio_path or not os.path.exists(audio_path):
            return TranscriptResult(success=False, error="Audio file not found")

        try:
            with self._lock:
                model = self._load_model()
                result = model.transcribe(
                    audio_path,
                    task="transcribe",
                    fp16=False,
                    verbose=None
                )
        except Exception as e:
            logger.error("Transcription failed: %s", str(e)[:300])
            return TranscriptResult(success=False, error=str(e)[:300])

        segments = [
            {
                "start": round(seg["start"], 2),
                "end": round(seg["end"], 2),
                "text": seg["text"].strip(),
            }
            for seg in result.get("segments", [])
        ]

        text = (result.get("text") or "").strip()
        language = result.get("language") or "unknown"
        duration = segments[-1]["end"] if segments else 0.0

        logger.info(
            "Transcription done: language=%s chars=%d segments=%d duration=%.0fs",
            language, len(text), len(segments), duration,
        )

        return TranscriptResult(
            text=text,
            language=language,
            duration=duration,
            segments=segments
        )

    async def transcribe(self, audio_path: str) -> TranscriptResult:
        """Async entry point: runs Whisper in a worker thread, one job at a time."""
        return await asyncio.to_thread(self._transcribe_sync, audio_path)