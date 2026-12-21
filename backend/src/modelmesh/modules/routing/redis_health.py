"""Redis-backed distributed EWMA latency and failure-rate tracker."""

from __future__ import annotations

from typing import cast

from redis.asyncio import Redis

from modelmesh.modules.routing.health import ModelTelemetryStats
from modelmesh.redis.client import RedisKeyBuilder

# Atomically updates EWMA latency and increments success counter in Redis.
# KEYS[1] = health hash key
# ARGV = [sample_ms, alpha, ttl_seconds]
# Returns: {ewma_ms_str, successes_str, failures_str}
_RECORD_SUCCESS_LUA = """
local key = KEYS[1]
local sample = tonumber(ARGV[1])
local alpha = tonumber(ARGV[2])
local ttl = tonumber(ARGV[3])

local raw = redis.call("HMGET", key, "ewma_ms", "successes", "failures")
local prev = tonumber(raw[1])
local successes = (tonumber(raw[2]) or 0) + 1
local failures = tonumber(raw[3]) or 0

local ewma = sample
if prev ~= nil then
    ewma = alpha * sample + (1.0 - alpha) * prev
end

redis.call("HSET", key, "ewma_ms", tostring(ewma), "successes", successes, "failures", failures)
redis.call("EXPIRE", key, ttl)
return {tostring(ewma), tostring(successes), tostring(failures)}
"""


class RedisModelHealthTracker:
    """Shares EWMA latency and failure-rate telemetry across multiple API workers."""

    def __init__(
        self,
        redis_client: Redis,
        keys: RedisKeyBuilder,
        *,
        alpha: float = 0.3,
        ttl_seconds: int = 3600,
    ) -> None:
        if not (0.0 < alpha <= 1.0):
            raise ValueError("alpha must be in (0, 1].")
        if ttl_seconds < 60:
            raise ValueError("ttl_seconds must be >= 60.")
        self._redis = redis_client
        self._keys = keys
        self._alpha = alpha
        self._ttl_seconds = ttl_seconds

    def _redis_key(self, provider: str, model: str) -> str:
        return self._keys.build("health", provider.strip().lower(), model.strip())

    async def record_success(
        self, provider: str, model: str, *, latency_ms: int
    ) -> ModelTelemetryStats:
        """Atomically record a successful call sample and return updated stats."""
        sample = max(0.0, float(latency_ms))
        res = cast(
            list[object],
            await self._redis.eval(  # type: ignore[misc]
                _RECORD_SUCCESS_LUA,
                1,
                self._redis_key(provider, model),
                str(sample),
                str(self._alpha),
                str(self._ttl_seconds),
            ),
        )
        ewma = float(str(res[0]))
        successes = int(str(res[1]))
        failures = int(str(res[2]))
        total = successes + failures
        failure_rate = (failures / total) if total > 0 else 0.0
        return ModelTelemetryStats(
            ewma_latency_ms=ewma,
            sample_count=total,
            failure_rate=failure_rate,
        )

    async def record_failure(self, provider: str, model: str) -> None:
        """Increment failure count and refresh TTL for a (provider, model)."""
        key = self._redis_key(provider, model)
        await self._redis.hincrby(key, "failures", 1)  # type: ignore[misc]
        await self._redis.expire(key, self._ttl_seconds)

    async def stats(self, provider: str, model: str) -> ModelTelemetryStats:
        """Fetch current EWMA latency and failure-rate snapshot from Redis."""
        raw = cast(
            dict[str, str],
            await self._redis.hgetall(self._redis_key(provider, model)),  # type: ignore[misc]
        )
        if not raw:
            return ModelTelemetryStats(ewma_latency_ms=None, sample_count=0, failure_rate=0.0)
        ewma_raw = raw.get("ewma_ms")
        ewma = float(ewma_raw) if ewma_raw is not None else None
        successes = int(raw.get("successes", "0"))
        failures = int(raw.get("failures", "0"))
        total = successes + failures
        failure_rate = (failures / total) if total > 0 else 0.0
        return ModelTelemetryStats(
            ewma_latency_ms=ewma,
            sample_count=total,
            failure_rate=failure_rate,
        )

    async def reset(self, provider: str, model: str) -> None:
        """Remove stored health metrics for a (provider, model)."""
        await self._redis.delete(self._redis_key(provider, model))
