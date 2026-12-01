from extractor.reel_extractor import ReelData
from transcriber.whisper_service import TranscriptResult
from utils.logger import get_logger

logger = get_logger(__name__)

MIN_TRANSCRIPT_WORDS = 3    # A transcript shorter than this is treated as "no speech"
MAX_TRANSCRIPT_CHARS = 12000

def _has_usable_transcript(transcript: TranscriptResult) -> bool:
    """Checks whether the transcript is successful and contains enough words to analyze."""
    return transcript.success and len(transcript.text.split()) >= MIN_TRANSCRIPT_WORDS

def has_analyzable_content(reel: ReelData, transcript: TranscriptResult) -> bool:
    """Checks whether the reel has a caption or a usable transcript to analyze."""
    return bool(reel.caption.strip()) or _has_usable_transcript(transcript)

def build_context(reel: ReelData, transcript: TranscriptResult) -> str:
    """Merge caption, transcript, metadata and hashtags into one text block for the LLM."""
    sections: list[str] = []

    # Caption
    caption = reel.caption.strip()
    sections.append("=== CAPTION ===\n" + (caption or "[No caption]"))

    # Transcript
    if _has_usable_transcript(transcript):
        text = transcript.text.strip()
        if len(text) > MAX_TRANSCRIPT_CHARS:
            text = text[:MAX_TRANSCRIPT_CHARS] + " [truncated]"

        lines = [f"=== AUDIO TRANSCRIPT (language: {transcript.language}) ==="]
        if transcript.language != "en":
            lines.append(
                f"Note: auto-transcribed speech in language '{transcript.language}'; "
                "it may contain recognition errors. Trust the caption where they disagree."
            )
        lines.append(text)
        sections.append("\n".join(lines))
    else:
        reason = (
            "[Transcript unavailable]"
            if not transcript.success
            else "[No usable speech detected]"
        )
        sections.append("=== AUDIO TRANSCRIPT ===\n" + reason)

    # Metadata
    meta = [
        "=== REEL METADATA ===",
        f"Creator: {reel.uploader or 'Unknown'}",
        f"Platform: {reel.platform}",
    ]
    if reel.duration:
        meta.append(f"Duration: {reel.duration:.0f}s")
    if reel.view_count:
        meta.append(f"Views: {reel.view_count:,}")
    if reel.like_count:
        meta.append(f"Likes: {reel.like_count:,}")
    if reel.comment_count:
        meta.append(f"Comments: {reel.comment_count:,}")
    sections.append("\n".join(meta))

    # Hashtags
    if reel.hashtags:
        sections.append(
            "=== HASHTAGS ===\n" + ", ".join(f"#{tag}" for tag in reel.hashtags)
        )

    context = "\n\n".join(sections)
    logger.info(
        "Context built: chars=%d has_caption=%s has_transcript=%s hashtags=%d",
        len(context), bool(caption), _has_usable_transcript(transcript), len(reel.hashtags),
    )
    return context