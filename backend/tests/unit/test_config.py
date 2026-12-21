"""Unit tests for Settings validation and production fail-fast invariants."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from modelmesh.core.config import Environment, Settings

_STRONG_JWT = "x" * 48
_STRONG_HMAC = "y" * 48


def test_parses_comma_separated_cors_origins() -> None:
    settings = Settings(
        APP_ENV=Environment.DEVELOPMENT,
        CORS_ALLOWED_ORIGINS="http://localhost:5173, https://admin.modelmesh.dev ",
    )
    assert settings.cors_allowed_origins == [
        "http://localhost:5173",
        "https://admin.modelmesh.dev",
    ]


def test_rejects_wildcard_cors_with_credentials() -> None:
    with pytest.raises(ValidationError, match="cannot include '\\*'"):
        Settings(
            APP_ENV=Environment.DEVELOPMENT,
            CORS_ALLOWED_ORIGINS="*",
            CORS_ALLOW_CREDENTIALS=True,
        )


def test_rejects_non_async_database_driver() -> None:
    with pytest.raises(ValidationError, match="postgresql\\+asyncpg://"):
        Settings(DATABASE_URL="postgresql://user:pass@localhost:5432/db")


def test_rejects_invalid_redis_scheme() -> None:
    with pytest.raises(ValidationError, match="redis://"):
        Settings(REDIS_URL="http://localhost:6379/0")


def test_production_rejects_placeholder_secrets() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
        Settings(
            APP_ENV=Environment.PRODUCTION,
            APP_DEBUG=False,
            DATABASE_URL="postgresql+asyncpg://app:strong-db-pw-999@db:5432/modelmesh",
            JWT_SECRET_KEY="replace-with-at-least-32-byte-random-secret",
            API_KEY_HMAC_SECRET=_STRONG_HMAC,
        )


def test_production_rejects_identical_jwt_and_hmac_secrets() -> None:
    with pytest.raises(ValidationError, match="must be distinct"):
        Settings(
            APP_ENV=Environment.PRODUCTION,
            APP_DEBUG=False,
            DATABASE_URL="postgresql+asyncpg://app:strong-db-pw-999@db:5432/modelmesh",
            JWT_SECRET_KEY=_STRONG_JWT,
            API_KEY_HMAC_SECRET=_STRONG_JWT,
        )


def test_production_rejects_debug_and_prompt_logging() -> None:
    with pytest.raises(ValidationError, match="APP_DEBUG"):
        Settings(
            APP_ENV=Environment.PRODUCTION,
            APP_DEBUG=True,
            DATABASE_URL="postgresql+asyncpg://app:strong-db-pw-999@db:5432/modelmesh",
            JWT_SECRET_KEY=_STRONG_JWT,
            API_KEY_HMAC_SECRET=_STRONG_HMAC,
        )

    with pytest.raises(ValidationError, match="LOG_PROMPT_CONTENT"):
        Settings(
            APP_ENV=Environment.PRODUCTION,
            APP_DEBUG=False,
            LOG_PROMPT_CONTENT=True,
            DATABASE_URL="postgresql+asyncpg://app:strong-db-pw-999@db:5432/modelmesh",
            JWT_SECRET_KEY=_STRONG_JWT,
            API_KEY_HMAC_SECRET=_STRONG_HMAC,
        )


def test_production_accepts_valid_configuration() -> None:
    settings = Settings(
        APP_ENV=Environment.PRODUCTION,
        APP_DEBUG=False,
        LOG_PROMPT_CONTENT=False,
        LOG_RESPONSE_CONTENT=False,
        DATABASE_URL="postgresql+asyncpg://app:strong-db-pw-999@db:5432/modelmesh",
        REDIS_URL="rediss://redis:6380/0",
        CORS_ALLOWED_ORIGINS="https://admin.modelmesh.dev",
        JWT_SECRET_KEY=_STRONG_JWT,
        API_KEY_HMAC_SECRET=_STRONG_HMAC,
    )
    assert settings.is_production_like is True
