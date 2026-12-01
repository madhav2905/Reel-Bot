from pydantic_settings import BaseSettings, SettingsConfigDict
from functools import lru_cache
from typing import Optional

class Settings(BaseSettings):
    """
    Centralized configuration class using Pydantic Settings.
    Automatically loads and validates environment variables from the .env file.
    """
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore"
    )

    # Core
    APP_ENV: str = "development"
    LOG_LEVEL: str = "INFO"
    PORT: int = 8080

    # Telegram
    TELEGRAM_BOT_TOKEN: str

    # Webhook
    WEBHOOK_URL: Optional[str] = None
    WEBHOOK_SECRET: Optional[str] = None

    # LLM
    GEMINI_MODEL: str
    GEMINI_API_KEY: str

    # Database
    DATABASE_URL: str

    # yt-dlp
    COOKIE_FILE: Optional[str] = None
    DOWNLOAD_DIR: str = "downloads"

    # Whisper
    WHISPER_MODEL: str = "small"

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"

    @property
    def use_webhook(self) -> bool:
        return bool(self.WEBHOOK_URL)

@lru_cache()
def get_settings() -> Settings:
    """Return cached singleton instance of configuration."""
    return Settings()