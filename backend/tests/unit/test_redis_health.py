"""Unit tests for RedisModelHealthTracker EWMA latency and failure-rate aggregation."""

from __future__ import annotations

from typing import Any

import pytest

from modelmesh.modules.routing.redis_health import RedisModelHealthTracker
from modelmesh.redis.client import RedisKeyBuilder


class _FakeHealthRedis:
    def __init__(self) -> None:
        self.hashes: dict[str, dict[str, str]] = {}
        self.ttls: dict[str, int] = {}

    async def eval(self, script: str, numkeys: int, *args: Any) -> list[str]:
        assert numkeys == 1
        assert "ewma" in script
        key = str(args[0])
        sample = float(args[1])
        alpha = float(args[2])
        ttl = int(args[3])
        h = self.hashes.setdefault(key, {})
        prev = float(h["ewma_ms"]) if "ewma_ms" in h else None
        successes = int(h.get("successes", "0")) + 1
        failures = int(h.get("failures", "0"))
        ewma = sample if prev is None else alpha * sample + (1.0 - alpha) * prev
        h.update({"ewma_ms": str(ewma), "successes": str(successes), "failures": str(failures)})
        self.ttls[key] = ttl
        return [str(ewma), str(successes), str(failures)]

    async def hincrby(self, key: str, field: str, amount: int) -> int:
        h = self.hashes.setdefault(key, {})
        updated = int(h.get(field, "0")) + amount
        h[field] = str(updated)
        return updated

    async def expire(self, key: str, ttl: int) -> bool:
        self.ttls[key] = ttl
        return True

    async def hgetall(self, key: str) -> dict[str, str]:
        return dict(self.hashes.get(key, {}))

    async def delete(self, key: str) -> int:
        return 1 if self.hashes.pop(key, None) is not None else 0


def test_validation_guards() -> None:
    redis = _FakeHealthRedis()
    with pytest.raises(ValueError, match="alpha"):
        RedisModelHealthTracker(redis, RedisKeyBuilder("mm"), alpha=0.0)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="ttl_seconds"):
        RedisModelHealthTracker(redis, RedisKeyBuilder("mm"), ttl_seconds=5)  # type: ignore[arg-type]


async def test_ewma_and_failure_rate_shared_across_instances() -> None:
    redis = _FakeHealthRedis()
    worker_a = RedisModelHealthTracker(redis, RedisKeyBuilder("mm"), alpha=0.5)  # type: ignore[arg-type]
    worker_b = RedisModelHealthTracker(redis, RedisKeyBuilder("mm"), alpha=0.5)  # type: ignore[arg-type]

    empty = await worker_a.stats("openai", "gpt-4o-mini")
    assert empty.ewma_latency_ms is None
    assert empty.sample_count == 0
    assert empty.failure_rate == 0.0

    first = await worker_a.record_success("openai", "gpt-4o-mini", latency_ms=100)
    assert first.ewma_latency_ms == 100.0
    assert first.sample_count == 1

    second = await worker_b.record_success("openai", "gpt-4o-mini", latency_ms=200)
    assert second.ewma_latency_ms == 150.0
    assert second.sample_count == 2

    await worker_a.record_failure("openai", "gpt-4o-mini")
    await worker_b.record_failure("openai", "gpt-4o-mini")
    snap = await worker_a.stats("openai", "gpt-4o-mini")
    assert snap.sample_count == 4
    assert snap.failure_rate == 0.5
    assert snap.ewma_latency_ms == 150.0

    await worker_b.reset("openai", "gpt-4o-mini")
    cleared = await worker_a.stats("openai", "gpt-4o-mini")
    assert cleared.sample_count == 0
