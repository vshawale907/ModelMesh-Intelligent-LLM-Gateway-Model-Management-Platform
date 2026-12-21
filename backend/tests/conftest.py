"""Shared Pytest fixtures for ModelMesh backend tests."""

from __future__ import annotations

from collections.abc import AsyncIterator
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from modelmesh.core.config import Environment, Settings
from modelmesh.main import create_app


@pytest.fixture
def test_settings() -> Settings:
    """Return isolated Settings suitable for unit and API tests."""
    return Settings(
        APP_ENV=Environment.TESTING,
        APP_DEBUG=False,
        LOG_FORMAT="json",
        LOG_LEVEL="INFO",
        CORS_ALLOWED_ORIGINS="http://localhost:5173",
        DATABASE_URL="postgresql+asyncpg://test:test@localhost:5432/modelmesh_test",
        REDIS_URL="redis://localhost:6379/15",
        JWT_SECRET_KEY="a" * 40,
        API_KEY_HMAC_SECRET="b" * 40,
    )


@pytest.fixture
def mock_db_manager() -> MagicMock:
    manager = MagicMock()
    manager.check_health = AsyncMock(return_value=True)
    manager.dispose = AsyncMock(return_value=None)
    return manager


@pytest.fixture
def mock_redis_manager() -> MagicMock:
    manager = MagicMock()
    manager.connect = AsyncMock(return_value=None)
    manager.close = AsyncMock(return_value=None)
    manager.check_health = AsyncMock(return_value=True)
    manager.client = MagicMock()
    return manager


@pytest.fixture
def test_app(
    test_settings: Settings,
    mock_db_manager: MagicMock,
    mock_redis_manager: MagicMock,
) -> FastAPI:
    """FastAPI app wired with mocked infrastructure managers."""
    return create_app(
        test_settings,
        db_manager=mock_db_manager,
        redis_manager=mock_redis_manager,
    )


@pytest.fixture
async def api_client(test_app: FastAPI) -> AsyncIterator[AsyncClient]:
    """Async HTTP client bound directly to the test FastAPI app."""
    transport = ASGITransport(app=test_app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client
