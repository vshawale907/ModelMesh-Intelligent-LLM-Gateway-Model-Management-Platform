"""Atomic multi-bucket Redis Lua token bucket rate limiter (RPM & TPM)."""

from __future__ import annotations

import asyncio
import math
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

from redis.asyncio import Redis

from modelmesh.core.exceptions import RateLimitExceededError
from modelmesh.redis.client import RedisKeyBuilder

RateLimitScope = Literal["organization", "user", "api_key"]
RateLimitMetric = Literal["rpm", "tpm"]

# Atomic all-or-nothing multi-bucket token bucket Lua script.
# Evaluates every bucket AFTER continuous refill; deducts ONLY if ALL buckets allow.
# KEYS = [bucket_key_1, bucket_key_2, ...]
# ARGV = [now_ts, bucket_count, (capacity_i, window_seconds_i, cost_i)...]
# Returns:
#   {1, min_remaining_index, remaining_tokens_1, ...} on allow
#   {0, rejected_index, retry_after_seconds, remaining_tokens_of_rejected} on deny
_MULTI_BUCKET_LUA = """
local now = tonumber(ARGV[1])
local count = tonumber(ARGV[2])

local states = {}
local base_arg = 3

for i = 1, count do
    local key = KEYS[i]
    local capacity = tonumber(ARGV[base_arg])
    local window = tonumber(ARGV[base_arg + 1])
    local cost = tonumber(ARGV[base_arg + 2])
    base_arg = base_arg + 3

    local refill_rate = capacity / window
    local raw = redis.call("HMGET", key, "tokens", "last_ts")
    local tokens = tonumber(raw[1])
    local last_ts = tonumber(raw[2])

    if tokens == nil or last_ts == nil then
        tokens = capacity
        last_ts = now
    else
        local elapsed = math.max(0, now - last_ts)
        tokens = math.min(capacity, tokens + elapsed * refill_rate)
        last_ts = now
    end

    if tokens < cost then
        local deficit = cost - tokens
        local retry_after = math.max(1, math.ceil(deficit / refill_rate))
        return {0, i, retry_after, math.floor(tokens)}
    end

    states[i] = {key, tokens - cost, last_ts, math.ceil(window * 2)}
end

local out = {1, 0}
for i = 1, count do
    local s = states[i]
    redis.call("HSET", s[1], "tokens", tostring(s[2]), "last_ts", tostring(s[3]))
    redis.call("EXPIRE", s[1], s[4])
    table.insert(out, math.floor(s[2]))
end
return out
"""

# Refunds unused estimated TPM tokens safely up to bucket capacity.
_REFUND_LUA = """
local key = KEYS[1]
local capacity = tonumber(ARGV[1])
local amount = tonumber(ARGV[2])
local raw = redis.call("HGET", key, "tokens")
if raw == nil or raw == false then
    return capacity
end
local updated = math.min(capacity, tonumber(raw) + amount)
redis.call("HSET", key, "tokens", tostring(updated))
return math.floor(updated)
"""


@dataclass(frozen=True, slots=True)
class TokenBucketSpec:
    """Single rate-limit bucket definition (capacity per window_seconds)."""

    key: str
    scope: RateLimitScope
    metric: RateLimitMetric
    capacity: int
    window_seconds: float = 60.0
    cost: int = 1


@dataclass(frozen=True, slots=True)
class RateLimitResult:
    """Outcome of checking/consuming one or more rate-limit buckets."""

    allowed: bool
    rejected_scope: RateLimitScope | None = None
    rejected_metric: RateLimitMetric | None = None
    retry_after_seconds: int | None = None
    remaining_by_key: dict[str, int] | None = None
    limits_by_key: dict[str, int] | None = None

    def to_headers(
        self, *, rpm_key: str | None = None, tpm_key: str | None = None
    ) -> dict[str, str]:
        headers: dict[str, str] = {}
        remaining = self.remaining_by_key or {}
        limits = self.limits_by_key or {}
        if rpm_key and rpm_key in limits:
            headers["X-RateLimit-Limit-RPM"] = str(limits[rpm_key])
            headers["X-RateLimit-Remaining-RPM"] = str(remaining.get(rpm_key, 0))
        if tpm_key and tpm_key in limits:
            headers["X-RateLimit-Limit-TPM"] = str(limits[tpm_key])
            headers["X-RateLimit-Remaining-TPM"] = str(remaining.get(tpm_key, 0))
        if not self.allowed and self.retry_after_seconds is not None:
            headers["Retry-After"] = str(self.retry_after_seconds)
        return headers


class TokenBucketBackendProtocol(Protocol):
    async def consume_all(self, buckets: Sequence[TokenBucketSpec]) -> RateLimitResult: ...

    async def refund(self, *, key: str, capacity: int, amount: int) -> None: ...


class RedisTokenBucketBackend:
    """Production atomic multi-bucket token bucket backed by Redis Lua scripts."""

    def __init__(self, redis: Redis, *, clock: Callable[[], float] = time.time) -> None:
        self._redis = redis
        self._clock = clock

    async def consume_all(self, buckets: Sequence[TokenBucketSpec]) -> RateLimitResult:
        if not buckets:
            return RateLimitResult(allowed=True, remaining_by_key={}, limits_by_key={})

        keys = [b.key for b in buckets]
        argv: list[str] = [str(self._clock()), str(len(buckets))]
        for bucket in buckets:
            argv.extend((str(bucket.capacity), str(bucket.window_seconds), str(bucket.cost)))

        raw = await self._redis.eval(_MULTI_BUCKET_LUA, len(keys), *keys, *argv)  # type: ignore[misc]
        allowed = int(raw[0]) == 1
        limits = {b.key: b.capacity for b in buckets}

        if not allowed:
            rejected_idx = int(raw[1]) - 1
            rejected = buckets[rejected_idx]
            return RateLimitResult(
                allowed=False,
                rejected_scope=rejected.scope,
                rejected_metric=rejected.metric,
                retry_after_seconds=int(raw[2]),
                remaining_by_key={rejected.key: int(raw[3])},
                limits_by_key=limits,
            )

        remaining = {b.key: int(raw[2 + idx]) for idx, b in enumerate(buckets)}
        return RateLimitResult(
            allowed=True,
            remaining_by_key=remaining,
            limits_by_key=limits,
        )

    async def refund(self, *, key: str, capacity: int, amount: int) -> None:
        if amount <= 0:
            return
        await self._redis.eval(_REFUND_LUA, 1, key, str(capacity), str(amount))  # type: ignore[misc]


class InMemoryTokenBucketBackend:
    """Asyncio-locked atomic multi-bucket backend for unit and concurrency testing."""

    def __init__(self, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = asyncio.Lock()
        self._state: dict[str, tuple[float, float]] = {}

    async def consume_all(self, buckets: Sequence[TokenBucketSpec]) -> RateLimitResult:
        if not buckets:
            return RateLimitResult(allowed=True, remaining_by_key={}, limits_by_key={})

        limits = {b.key: b.capacity for b in buckets}
        async with self._lock:
            now = self._clock()
            pending: list[tuple[str, float, float]] = []

            for bucket in buckets:
                refill_rate = bucket.capacity / bucket.window_seconds
                stored = self._state.get(bucket.key)
                if stored is None:
                    tokens = float(bucket.capacity)
                else:
                    prev_tokens, last_ts = stored
                    elapsed = max(0.0, now - last_ts)
                    tokens = min(float(bucket.capacity), prev_tokens + elapsed * refill_rate)

                if tokens < bucket.cost:
                    deficit = bucket.cost - tokens
                    retry_after = max(1, math.ceil(deficit / refill_rate))
                    return RateLimitResult(
                        allowed=False,
                        rejected_scope=bucket.scope,
                        rejected_metric=bucket.metric,
                        retry_after_seconds=retry_after,
                        remaining_by_key={bucket.key: math.floor(tokens)},
                        limits_by_key=limits,
                    )

                pending.append((bucket.key, tokens - bucket.cost, now))

            remaining: dict[str, int] = {}
            for key, new_tokens, ts in pending:
                self._state[key] = (new_tokens, ts)
                remaining[key] = math.floor(new_tokens)

            return RateLimitResult(
                allowed=True,
                remaining_by_key=remaining,
                limits_by_key=limits,
            )

    async def refund(self, *, key: str, capacity: int, amount: int) -> None:
        if amount <= 0:
            return
        async with self._lock:
            stored = self._state.get(key)
            if stored is None:
                return
            tokens, ts = stored
            self._state[key] = (min(float(capacity), tokens + amount), ts)


class RateLimiterService:
    """Enforces atomic org, user, and API-key RPM/TPM token buckets."""

    def __init__(
        self,
        backend: TokenBucketBackendProtocol,
        key_builder: RedisKeyBuilder | None = None,
    ) -> None:
        self._backend = backend
        self._keys = key_builder or RedisKeyBuilder("modelmesh")

    def build_key(self, scope: RateLimitScope, entity_id: str, metric: RateLimitMetric) -> str:
        return self._keys.build("ratelimit", scope, entity_id, metric)

    async def check_and_consume(
        self,
        *,
        organization_id: str,
        user_id: str | None = None,
        api_key_id: str | None = None,
        org_rpm: int | None = None,
        org_tpm: int | None = None,
        user_rpm: int | None = None,
        user_tpm: int | None = None,
        api_key_rpm: int | None = None,
        api_key_tpm: int | None = None,
        estimated_tokens: int = 0,
    ) -> RateLimitResult:
        buckets: list[TokenBucketSpec] = []

        if org_rpm is not None and org_rpm > 0:
            buckets.append(
                TokenBucketSpec(
                    key=self.build_key("organization", organization_id, "rpm"),
                    scope="organization",
                    metric="rpm",
                    capacity=org_rpm,
                    cost=1,
                )
            )
        if org_tpm is not None and org_tpm > 0 and estimated_tokens > 0:
            buckets.append(
                TokenBucketSpec(
                    key=self.build_key("organization", organization_id, "tpm"),
                    scope="organization",
                    metric="tpm",
                    capacity=org_tpm,
                    cost=estimated_tokens,
                )
            )
        if user_id and user_rpm is not None and user_rpm > 0:
            buckets.append(
                TokenBucketSpec(
                    key=self.build_key("user", user_id, "rpm"),
                    scope="user",
                    metric="rpm",
                    capacity=user_rpm,
                    cost=1,
                )
            )
        if user_id and user_tpm is not None and user_tpm > 0 and estimated_tokens > 0:
            buckets.append(
                TokenBucketSpec(
                    key=self.build_key("user", user_id, "tpm"),
                    scope="user",
                    metric="tpm",
                    capacity=user_tpm,
                    cost=estimated_tokens,
                )
            )
        if api_key_id and api_key_rpm is not None and api_key_rpm > 0:
            buckets.append(
                TokenBucketSpec(
                    key=self.build_key("api_key", api_key_id, "rpm"),
                    scope="api_key",
                    metric="rpm",
                    capacity=api_key_rpm,
                    cost=1,
                )
            )
        if api_key_id and api_key_tpm is not None and api_key_tpm > 0 and estimated_tokens > 0:
            buckets.append(
                TokenBucketSpec(
                    key=self.build_key("api_key", api_key_id, "tpm"),
                    scope="api_key",
                    metric="tpm",
                    capacity=api_key_tpm,
                    cost=estimated_tokens,
                )
            )

        result = await self._backend.consume_all(buckets)
        if not result.allowed:
            raise RateLimitExceededError(
                f"Rate limit exceeded for {result.rejected_scope} {result.rejected_metric}.",
                code="rate_limit_exceeded",
                retry_after_seconds=result.retry_after_seconds,
                details={
                    "scope": result.rejected_scope,
                    "metric": result.rejected_metric,
                },
            )
        return result

    async def reconcile_tokens(
        self,
        *,
        scope: RateLimitScope,
        entity_id: str,
        capacity: int,
        estimated_tokens: int,
        actual_tokens: int,
    ) -> None:
        """Refund over-estimated TPM tokens after a call completes."""
        refund_amount = estimated_tokens - actual_tokens
        if refund_amount > 0:
            await self._backend.refund(
                key=self.build_key(scope, entity_id, "tpm"),
                capacity=capacity,
                amount=refund_amount,
            )
