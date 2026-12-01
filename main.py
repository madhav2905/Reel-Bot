import secrets
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response, status

from api.routes import router as api_router
from bot.webhook import build_webhook_application, enqueue_update, start_bot, stop_bot
from database.connection import check_db, close_db, init_db
from pipeline.orchestrator import get_pipeline
from utils.config import get_settings
from utils.logger import setup_logging, get_logger

# Configuration
settings = get_settings()

# Logging
setup_logging(settings.LOG_LEVEL)
logger = get_logger(__name__)

# Application lifecycle
@asynccontextmanager
async def lifespan(app: FastAPI):

    logger.info("Starting ReelMind AI")
    logger.info("Environment : %s", settings.APP_ENV)
    logger.info("Log Level   : %s", settings.LOG_LEVEL)
    logger.info("Gemini Model: %s", settings.GEMINI_MODEL)

    await init_db()
    get_pipeline()

    app.state.bot_app = None
    if settings.use_webhook:
        app.state.bot_app = build_webhook_application()
        await start_bot(app.state.bot_app)
    else:
        logger.info("Webhook mode off (no WEBHOOK_URL). Run 'python -m bot.polling' for the bot")

    yield

    if app.state.bot_app is not None:
        await stop_bot(app.state.bot_app)
    await close_db()

    logger.info("Shutting down ReelMind AI")

# FastAPI application
app = FastAPI(
    title="ReelMind AI",
    description="AI-powered Instagram Reel Summarizer",
    version="1.0.0",
    docs_url="/docs" if not settings.is_production else None,
    redoc_url=None,
    lifespan=lifespan
)

app.include_router(api_router)

# Root endpoint
@app.get("/", tags=["Info"])
async def root():
    return {
        "service": app.title,
        "description": app.description,
        "version": app.version,
        "docs": "/docs" if not settings.is_production else None,
        "health": "/health"
    }

# Health check
@app.get("/health", tags=["Health"])
async def health_check(response: Response):
    db_ok = await check_db()
    if not db_ok:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {
        "status": "ok" if db_ok else "degraded",
        "service": "ReelMind AI",
        "environment": settings.APP_ENV,
        "database": "up" if db_ok else "down"
    }

# Telegram webhook
@app.post("/webhook", include_in_schema=False)
async def telegram_webhook(request: Request):
    bot_app = request.app.state.bot_app
    if bot_app is None:
        raise HTTPException(status_code=404, detail="Not found")

    token = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not secrets.compare_digest(token.encode(), settings.WEBHOOK_SECRET.encode()):
        logger.warning("Webhook request rejected: bad secret token")
        raise HTTPException(status_code=403, detail="Forbidden")

    try:
        data = await request.json()
        await enqueue_update(bot_app, data)
    except Exception:
        logger.exception("Failed to enqueue Telegram update")

    return {"ok": True}

# Application entry point
if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=settings.PORT,
        reload=not settings.is_production
    )