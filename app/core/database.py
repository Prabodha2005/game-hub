"""Async PostgreSQL engine, session factory, and health check utilities."""

from collections.abc import AsyncGenerator
import logging
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import normalize_postgres_url, settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    """Base declarative class for PostgreSQL ORM models."""


engine: AsyncEngine = create_async_engine(
    normalize_postgres_url(settings.DATABASE_URL),
    echo=settings.DEBUG,
    pool_pre_ping=True,
    pool_size=5,
    max_overflow=10,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Yield an async SQLAlchemy session for FastAPI route dependencies."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()


async def check_postgres_health() -> dict[str, Any]:
    """Verify PostgreSQL connectivity by executing a lightweight SELECT 1."""
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return {"status": "up"}
    except Exception as exc:
        logger.warning("PostgreSQL health check failed: %s", exc)
        return {"status": "down", "detail": str(exc)}


async def init_db() -> None:
    """Create database tables on startup if they do not exist yet."""
    import app.models  # noqa: F401 — ensure ORM models are registered on Base.metadata

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def close_db() -> None:
    """Dispose the async database engine on application shutdown."""
    await engine.dispose()
