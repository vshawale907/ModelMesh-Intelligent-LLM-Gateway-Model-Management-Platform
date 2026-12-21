"""Asynchronous Redis connection pool lifecycle, health probe, and key builder."""

from __future__ import annotations

import asyncio
import logging

import redis.asyncio as redis_async
from redis.asyncio import ConnectionPool, Redis

from modelmesh.core.config import Settings

logger = logging.getLogger(__name__)


class RedisKeyBuilder:
    """Produces consistent, versioned, namespaced Redis keys."""

    def __init__(self, prefix: str = "modelmesh") -> None:
        cleaned = prefix.strip().strip(":")
        if not cleaned:
            raise ValueError("Redis key prefix must not be empty.")
        self._prefix = cleaned

    def build(self, *parts: str) -> str:
        """Join non-empty segments under the configured prefix."""
        cleaned_parts = [part.strip(":") for part in parts if part and part.strip(":")]
        if not cleaned_parts:
            raise ValueError("At least one Redis key segment is required.")
        return ":".join((self._prefix, *cleaned_parts))


class RedisManager:
    """Owns the shared async Redis connection pool and client."""

    def __init__(self, settings: Settings) -> None:
        self._url = settings.redis_url.get_secret_value()
        self._connect_timeout = settings.redis_connect_timeout_seconds
        self._socket_timeout = settings.redis_socket_timeout_seconds
        self._keys = RedisKeyBuilder(settings.redis_key_prefix)
        self._pool: ConnectionPool | None = None
        self._client: Redis | None = None

    @property
    def keys(self) -> RedisKeyBuilder:
        return self._keys

    @property
    def client(self) -> Redis:
        if self._client is None:
            raise RuntimeError("RedisManager is not initialized. Call connect() first.")
        return self._client

    async def connect(self) -> None:
        """Initialize the shared Redis connection pool and client."""
        if self._client is not None:
            return
        self._pool = ConnectionPool.from_url(
            self._url,
            decode_responses=True,
            socket_connect_timeout=self._connect_timeout,
            socket_timeout=self._socket_timeout,
            health_check_interval=30,
        )
        self._client = redis_async.Redis(connection_pool=self._pool)
        logger.info("Redis connection pool initialized")

    async def check_health(self, *, timeout_seconds: float = 3.0) -> bool:
        """Ping Redis to verify connectivity."""
        if self._client is None:
            return False
        try:
            async with asyncio.timeout(timeout_seconds):
                result = await self._client.ping()
            return bool(result)
        except Exception as exc:
            logger.warning("Redis health check failed", extra={"error_type": type(exc).__name__})
            return False

    async def close(self) -> None:
        """Close the Redis client and disconnect pooled sockets."""
        if self._client is not None:
            await self._client.aclose()
            self._client = None
        if self._pool is not None:
            await self._pool.disconnect()
            self._pool = None
        logger.info("Redis connection pool closed")
