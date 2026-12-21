"""Asynchronous SQLAlchemy 2.x engine, connection pool, and session lifecycle."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from modelmesh.core.config import Settings

logger = logging.getLogger(__name__)


class DatabaseManager:
    """Owns the shared async SQLAlchemy engine and session factory."""

    def __init__(self, settings: Settings) -> None:
        self._engine: AsyncEngine = create_async_engine(
            settings.database_url.get_secret_value(),
            echo=settings.database_echo,
            pool_size=settings.database_pool_size,
            max_overflow=settings.database_max_overflow,
            pool_timeout=settings.database_pool_timeout_seconds,
            pool_recycle=settings.database_pool_recycle_seconds,
            pool_pre_ping=True,
        )
        self._session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
            bind=self._engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )

    @property
    def engine(self) -> AsyncEngine:
        return self._engine

    @property
    def session_factory(self) -> async_sessionmaker[AsyncSession]:
        return self._session_factory

    async def session(self) -> AsyncIterator[AsyncSession]:
        """Yield an async session; caller controls explicit commit/rollback boundaries."""
        async with self._session_factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    async def check_health(self, *, timeout_seconds: float = 3.0) -> bool:
        """Execute a lightweight connectivity probe against PostgreSQL."""
        try:
            async with asyncio.timeout(timeout_seconds), self._engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return True
        except Exception as exc:
            logger.warning("Database health check failed", extra={"error_type": type(exc).__name__})
            return False

    async def dispose(self) -> None:
        """Close all pooled database connections gracefully."""
        await self._engine.dispose()
        logger.info("Database connection pool disposed")
