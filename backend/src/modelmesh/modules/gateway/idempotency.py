"""Idempotency deduplication store preventing duplicate billable gateway requests."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any, Protocol

from redis.asyncio import Redis

from modelmesh.redis.client import RedisKeyBuilder


class IdempotencyStoreProtocol(Protocol):
    async def get(self, *, organization_id: str, key: str) -> dict[str, Any] | None: ...

    async def set(
        self,
        *,
        organization_id: str,
        key: str,
        payload: dict[str, Any],
        ttl_seconds: int = 300,
    ) -> None: ...


class RedisIdempotencyStore:
    """Stores short-TTL JSON responses keyed by (organization_id, idempotency_key)."""

    def __init__(self, redis: Redis, key_builder: RedisKeyBuilder) -> None:
        self._redis = redis
        self._keys = key_builder

    def _build(self, organization_id: str, key: str) -> str:
        return self._keys.build("idempotency", organization_id, key.strip())

    async def get(self, *, organization_id: str, key: str) -> dict[str, Any] | None:
        raw = await self._redis.get(self._build(organization_id, key))
        if raw is None:
            return None
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else None

    async def set(
        self,
        *,
        organization_id: str,
        key: str,
        payload: dict[str, Any],
        ttl_seconds: int = 300,
    ) -> None:
        if ttl_seconds <= 0:
            return
        await self._redis.set(
            self._build(organization_id, key),
            json.dumps(payload, default=str),
            ex=ttl_seconds,
        )


class InMemoryIdempotencyStore:
    """TTL-aware in-memory idempotency store for unit and API tests."""

    def __init__(self, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._entries: dict[tuple[str, str], tuple[str, float]] = {}

    async def get(self, *, organization_id: str, key: str) -> dict[str, Any] | None:
        lookup = (organization_id, key.strip())
        entry = self._entries.get(lookup)
        if entry is None:
            return None
        raw, expires_at = entry
        if self._clock() >= expires_at:
            self._entries.pop(lookup, None)
            return None
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else None

    async def set(
        self,
        *,
        organization_id: str,
        key: str,
        payload: dict[str, Any],
        ttl_seconds: int = 300,
    ) -> None:
        if ttl_seconds <= 0:
            return
        self._entries[(organization_id, key.strip())] = (
            json.dumps(payload, default=str),
            self._clock() + ttl_seconds,
        )
