from telegram import Update
from telegram.ext import Application

from bot.handlers import setup_handlers
from utils.config import get_settings
from utils.logger import get_logger

logger = get_logger(__name__)
settings = get_settings()

def build_webhook_application() -> Application:
    """Build the bot for webhook mode."""
    app = (
        Application.builder()
        .token(settings.TELEGRAM_BOT_TOKEN)
        .updater(None)
        .concurrent_updates(True)
        .build()
    )
    setup_handlers(app)
    return app

async def start_bot(app: Application) -> None:
    if not settings.WEBHOOK_SECRET:
        raise RuntimeError("WEBHOOK_SECRET must be set when WEBHOOK_URL is set")

    await app.initialize()
    await app.start()

    url = f"{settings.WEBHOOK_URL.rstrip('/')}/webhook"
    await app.bot.set_webhook(
        url=url,
        secret_token=settings.WEBHOOK_SECRET,
        allowed_updates=[Update.MESSAGE],
        drop_pending_updates=True
    )
    logger.info("Telegram webhook set: %s", url)

async def stop_bot(app: Application) -> None:
    await app.stop()
    await app.shutdown()

async def enqueue_update(app: Application, data: dict) -> None:
    """Hand a raw Telegram update to the bot and return immediately."""
    update = Update.de_json(data, app.bot)
    await app.update_queue.put(update)