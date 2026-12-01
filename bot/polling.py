from telegram import Update
from telegram.ext import Application, ApplicationBuilder

from bot.handlers import setup_handlers
from database.connection import close_db, init_db
from pipeline.orchestrator import get_pipeline
from utils.config import get_settings
from utils.logger import get_logger, setup_logging

settings = get_settings()
setup_logging(settings.LOG_LEVEL)
logger = get_logger(__name__)

async def _on_startup(app: Application) -> None:
    await init_db()
    get_pipeline()
    logger.info("Bot is ready. Send a reel link in Telegram. Press Ctrl+C to stop.")

async def _on_shutdown(app: Application) -> None:
    await close_db()
    logger.info("Bot stopped")

def main() -> None:
    if not settings.TELEGRAM_BOT_TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is missing in your environment/.env")
    
    logger.info("Starting ReelMind AI bot (polling)")

    app = (
        ApplicationBuilder()
        .token(settings.TELEGRAM_BOT_TOKEN)
        .concurrent_updates(True)
        .post_init(_on_startup)
        .post_shutdown(_on_shutdown)
        .build()
    )
    setup_handlers(app)
    app.run_polling(allowed_updates=[Update.MESSAGE], drop_pending_updates=True)

if __name__ == "__main__":
    main()