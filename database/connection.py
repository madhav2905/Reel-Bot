from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from utils.config import get_settings
from utils.logger import get_logger
from database.models import Base

logger = get_logger(__name__)
settings = get_settings()

def _normalize_async_url(url: str) -> str:
    """
    Ensure PostgreSQL URLs use the asyncpg driver.
    Hosts like Railway give postgres:// or postgresql:// URLs; asyncpg needs +asyncpg.
    """
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+asyncpg://" + url[len(prefix):]
    return url

engine = create_async_engine(
    _normalize_async_url(settings.DATABASE_URL),
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=10
)

SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

@asynccontextmanager
async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """Provide a database session with automatic commit and rollback."""
    async with SessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise

async def init_db() -> None:
    """Create database tables if they don't already exist."""
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        logger.info("Database tables ready")
    except Exception as e:
        logger.error("Failed to initialize database: %s", str(e)[:200])
        raise

async def check_db() -> bool:
    """Check whether the database is reachable."""
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception as e:
        logger.error("Database check failed: %s", str(e)[:200])
        return False

async def close_db() -> None:
    """Dispose of all database connections during application shutdown."""
    await engine.dispose()