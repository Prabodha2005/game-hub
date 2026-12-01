"""Health check endpoint verifying PostgreSQL and Redis connectivity."""

import asyncio

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.core.database import check_postgres_health
from app.core.redis_client import check_redis_health

router = APIRouter(tags=["Health"])


@router.get("/health", summary="Check application, PostgreSQL, and Redis health")
async def health_check() -> JSONResponse:
    """Verify PostgreSQL and Redis connectivity concurrently."""
    postgres_status, redis_status = await asyncio.gather(
        check_postgres_health(),
        check_redis_health(),
    )

    all_healthy = (
        postgres_status["status"] == "up" and redis_status["status"] == "up"
    )
    http_status = (
        status.HTTP_200_OK
        if all_healthy
        else status.HTTP_503_SERVICE_UNAVAILABLE
    )

    return JSONResponse(
        status_code=http_status,
        content={
            "status": "ok" if all_healthy else "degraded",
            "app": settings.APP_NAME,
            "environment": settings.APP_ENV,
            "services": {
                "postgres": postgres_status,
                "redis": redis_status,
            },
        },
    )
