"""Application configuration managed via environment variables."""

from functools import lru_cache
import json
from typing import Any

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_postgres_url(url: str) -> str:
    """Normalize postgres:// or postgresql:// URLs to SQLAlchemy's asyncpg driver scheme."""
    cleaned = url.strip()
    if cleaned.startswith("postgres://"):
        return "postgresql+asyncpg://" + cleaned[len("postgres://") :]
    if cleaned.startswith("postgresql://"):
        return "postgresql+asyncpg://" + cleaned[len("postgresql://") :]
    return cleaned


class Settings(BaseSettings):
    """Typed runtime settings loaded from environment variables or .env."""

    APP_NAME: str = "Online Game Hub"
    APP_ENV: str = "development"
    DEBUG: bool = True
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    AUTH_SECRET: str = "gamehub_dev_secret_change_in_production"
    CORS_ORIGINS: list[str] | str = [
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ]

    DATABASE_URL: str = (
        "postgresql+asyncpg://gamehub:gamehub_secret@postgres:5432/gamehub_db"
    )
    REDIS_URL: str = "redis://redis:6379/0"

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def _normalize_database_url(cls, value: Any) -> str:
        if isinstance(value, str):
            return normalize_postgres_url(value)
        return value

    @field_validator("CORS_ORIGINS", mode="after")
    @classmethod
    def _parse_cors_origins(cls, value: list[str] | str) -> list[str]:
        if isinstance(value, str):
            trimmed = value.strip()
            if trimmed.startswith("["):
                parsed = json.loads(trimmed)
                if isinstance(parsed, list):
                    return [str(item).strip() for item in parsed if str(item).strip()]
            return [item.strip() for item in trimmed.split(",") if item.strip()]
        return value

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()


settings = get_settings()
