"""FastAPI dependency injection providers."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated, cast

from fastapi import Depends, Request
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from modelmesh.core.config import Settings
from modelmesh.db.session import DatabaseManager
from modelmesh.redis.client import RedisManager


def get_app_settings(request: Request) -> Settings:
    """Resolve the active Settings instance stored on app state."""
    return cast(Settings, request.app.state.settings)


def get_db_manager(request: Request) -> DatabaseManager:
    """Resolve the shared DatabaseManager from app state."""
    return cast(DatabaseManager, request.app.state.db_manager)


def get_redis_manager(request: Request) -> RedisManager:
    """Resolve the shared RedisManager from app state."""
    return cast(RedisManager, request.app.state.redis_manager)


async def get_db_session(
    db_manager: Annotated[DatabaseManager, Depends(get_db_manager)],
) -> AsyncIterator[AsyncSession]:
    """Yield a scoped async SQLAlchemy session for the current request."""
    async for session in db_manager.session():
        yield session


def get_redis(
    redis_manager: Annotated[RedisManager, Depends(get_redis_manager)],
) -> Redis:
    """Return the shared async Redis client."""
    return redis_manager.client


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
DbManagerDep = Annotated[DatabaseManager, Depends(get_db_manager)]
RedisManagerDep = Annotated[RedisManager, Depends(get_redis_manager)]
DbSessionDep = Annotated[AsyncSession, Depends(get_db_session)]
RedisDep = Annotated[Redis, Depends(get_redis)]
