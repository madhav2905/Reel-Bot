from datetime import datetime, timezone

from sqlalchemy import DateTime, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

class Base(DeclarativeBase):
    """Base class for SQLAlchemy ORM models."""

def _utcnow() -> datetime:
    return datetime.now(timezone.utc)

class ReelRecord(Base):
    """Cached analysis record for a single Instagram Reel."""

    __tablename__ = "reel_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(String(2048))
    shortcode: Mapped[str] = mapped_column(String(32), unique=True, index=True)

    # From the extractor
    uploader: Mapped[str] = mapped_column(String(255), default="")
    caption: Mapped[str] = mapped_column(Text, default="")
    hashtags: Mapped[list[str]] = mapped_column(JSONB, default=list)

    # From whisper
    transcript: Mapped[str] = mapped_column(Text, default="")
    transcript_language: Mapped[str] = mapped_column(String(16), default="unknown")

    # From gemini (AnalysisResult)
    title: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str] = mapped_column(Text)
    detailed_summary: Mapped[str] = mapped_column(Text)
    key_takeaways: Mapped[list[str]] = mapped_column(JSONB, default=list)
    tools_mentioned: Mapped[list[str]] = mapped_column(JSONB, default=list)
    category: Mapped[str] = mapped_column(String(100))
    keywords: Mapped[list[str]] = mapped_column(JSONB, default=list)
    action_items: Mapped[list[str]] = mapped_column(JSONB, default=list)
    model_used: Mapped[str] = mapped_column(String(100))

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    def __repr__(self) -> str:
        return f"<Reel id={self.id} shortcode={self.shortcode!r}>"