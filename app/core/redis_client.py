"""Async Redis client lifecycle and health check utilities."""

import logging
from typing import Any

import redis.asyncio as aioredis
from redis.asyncio import Redis

from app.core.config import settings

logger = logging.getLogger(__name__)

_redis_client: Redis | None = None


def init_redis() -> Redis:
    """Initialize and store the shared async Redis client."""
    global _redis_client
    if _redis_client is None:
        _redis_client = aioredis.from_url(
            settings.REDIS_URL,
            encoding="utf-8",
            decode_responses=True,
        )
    return _redis_client


def get_redis() -> Redis:
    """Return the active async Redis client, initializing it if needed."""
    if _redis_client is None:
        return init_redis()
    return _redis_client


async def check_redis_health() -> dict[str, Any]:
    """Verify Redis connectivity by issuing a PING command."""
    try:
        client = get_redis()
        pong = await client.ping()
        if pong:
            return {"status": "up"}
        return {"status": "down", "detail": "Redis PING returned falsy response"}
    except Exception as exc:
        logger.warning("Redis health check failed: %s", exc)
        return {"status": "down", "detail": str(exc)}


async def close_redis() -> None:
    """Close the shared async Redis connection pool on shutdown."""
    global _redis_client
    if _redis_client is not None:
        await _redis_client.aclose()
        _redis_client = None
