"""Redis-backed distributed circuit breaker store with atomic Lua transitions."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import cast

from redis.asyncio import Redis

from modelmesh.modules.resilience.circuit_breaker import (
    CircuitBreakerConfig,
    CircuitBreakerSnapshot,
    CircuitState,
)
from modelmesh.redis.client import RedisKeyBuilder

# Atomically checks cooldown, transitions OPEN -> HALF_OPEN if elapsed, and
# reserves a half-open probe slot when allowed.
# KEYS[1] = breaker hash key
# ARGV = [now_ts, recovery_timeout_s, half_open_max_calls, ttl_seconds]
# Returns: {allowed (0|1), state, consecutive_failures, half_open_in_flight, opened_at_or_empty}
_ALLOW_REQUEST_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local recovery_timeout = tonumber(ARGV[2])
local half_open_max = tonumber(ARGV[3])
local ttl = tonumber(ARGV[4])

local raw = redis.call("HMGET", key, "state", "failures", "opened_at", "in_flight", "successes")
local state = raw[1] or "closed"
local failures = tonumber(raw[2]) or 0
local opened_at = tonumber(raw[3])
local in_flight = tonumber(raw[4]) or 0
local successes = tonumber(raw[5]) or 0

if state == "open" and opened_at ~= nil and (now - opened_at) >= recovery_timeout then
    state = "half_open"
    in_flight = 0
    successes = 0
    redis.call("HSET", key, "state", state, "in_flight", in_flight, "successes", successes)
    redis.call("EXPIRE", key, ttl)
end

local allowed = 0
if state == "closed" then
    allowed = 1
elseif state == "half_open" then
    if in_flight < half_open_max then
        in_flight = in_flight + 1
        allowed = 1
        redis.call("HSET", key, "in_flight", in_flight)
        redis.call("EXPIRE", key, ttl)
    end
end

local opened_out = ""
if opened_at ~= nil then
    opened_out = tostring(opened_at)
end
return {allowed, state, tostring(failures), tostring(in_flight), opened_out}
"""

# Atomically records a successful upstream call and closes half-open breakers.
# KEYS[1] = breaker hash key
# ARGV = [half_open_max_calls, ttl_seconds]
# Returns: new state string
_RECORD_SUCCESS_LUA = """
local key = KEYS[1]
local half_open_max = tonumber(ARGV[1])
local ttl = tonumber(ARGV[2])

local raw = redis.call("HMGET", key, "state", "in_flight", "successes")
local state = raw[1] or "closed"
local in_flight = tonumber(raw[2]) or 0
local successes = tonumber(raw[3]) or 0

if state == "half_open" then
    in_flight = math.max(0, in_flight - 1)
    successes = successes + 1
    if successes >= half_open_max then
        state = "closed"
        redis.call(
            "HSET", key,
            "state", "closed",
            "failures", 0,
            "in_flight", 0,
            "successes", 0
        )
        redis.call("HDEL", key, "opened_at")
    else
        redis.call("HSET", key, "in_flight", in_flight, "successes", successes)
    end
    redis.call("EXPIRE", key, ttl)
else
    redis.call("HSET", key, "state", "closed", "failures", 0, "in_flight", 0, "successes", 0)
    redis.call("HDEL", key, "opened_at")
    redis.call("EXPIRE", key, ttl)
end
return state
"""

# Atomically records a failure; opens the circuit on threshold or failed half-open probe.
# Non-retryable client/validation errors (retryable=0) never trip the breaker.
# KEYS[1] = breaker hash key
# ARGV = [now_ts, failure_threshold, retryable (0|1), ttl_seconds]
# Returns: new state string
_RECORD_FAILURE_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local threshold = tonumber(ARGV[2])
local retryable = tonumber(ARGV[3])
local ttl = tonumber(ARGV[4])

local raw = redis.call("HMGET", key, "state", "failures", "in_flight")
local state = raw[1] or "closed"
local failures = tonumber(raw[2]) or 0
local in_flight = tonumber(raw[3]) or 0

if state == "half_open" then
    in_flight = math.max(0, in_flight - 1)
    if retryable == 1 then
        state = "open"
        redis.call(
            "HSET", key,
            "state", "open",
            "opened_at", tostring(now),
            "in_flight", 0,
            "successes", 0
        )
    else
        redis.call("HSET", key, "in_flight", in_flight)
    end
    redis.call("EXPIRE", key, ttl)
    return state
end

if retryable ~= 1 then
    return state
end

failures = failures + 1
if failures >= threshold then
    state = "open"
    redis.call(
        "HSET", key,
        "state", "open",
        "failures", failures,
        "opened_at", tostring(now),
        "in_flight", 0,
        "successes", 0
    )
else
    redis.call("HSET", key, "state", state, "failures", failures)
end
redis.call("EXPIRE", key, ttl)
return state
"""


class RedisCircuitBreakerStore:
    """Multi-worker safe circuit breaker registry backed by atomic Redis Lua scripts.

    Uses wall-clock UTC epoch timestamps so multiple API processes share identical
    cooldown deadlines across containers and hosts.
    """

    def __init__(
        self,
        redis_client: Redis,
        keys: RedisKeyBuilder,
        config: CircuitBreakerConfig | None = None,
        *,
        ttl_seconds: int = 3600,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if ttl_seconds < 60:
            raise ValueError("ttl_seconds must be >= 60.")
        self._redis = redis_client
        self._keys = keys
        self._config = config or CircuitBreakerConfig()
        self._ttl_seconds = ttl_seconds
        self._clock = clock

    @staticmethod
    def make_key(provider: str, model: str) -> str:
        return f"{provider.strip().lower()}:{model.strip()}"

    def _redis_key(self, provider: str, model: str) -> str:
        return self._keys.build("cb", provider.strip().lower(), model.strip())

    async def snapshot(self, provider: str, model: str) -> CircuitBreakerSnapshot:
        """Read current breaker state, reflecting elapsed cooldown without mutating probes."""
        key = self._redis_key(provider, model)
        raw = cast(
            dict[str, str],
            await self._redis.hgetall(key),  # type: ignore[misc]
        )
        state = CircuitState(raw.get("state", CircuitState.CLOSED.value))
        failures = int(raw.get("failures", "0"))
        in_flight = int(raw.get("in_flight", "0"))
        opened_raw = raw.get("opened_at")
        opened_at = float(opened_raw) if opened_raw else None

        now = self._clock()
        if (
            state == CircuitState.OPEN
            and opened_at is not None
            and (now - opened_at) >= self._config.recovery_timeout_seconds
        ):
            state = CircuitState.HALF_OPEN
            in_flight = 0

        return CircuitBreakerSnapshot(
            key=self.make_key(provider, model),
            state=state,
            consecutive_failures=failures,
            half_open_in_flight=in_flight,
            opened_at=opened_at,
        )

    async def is_available(self, provider: str, model: str) -> bool:
        """Non-mutating availability check used during routing candidate selection."""
        snap = await self.snapshot(provider, model)
        if snap.state == CircuitState.CLOSED:
            return True
        if snap.state == CircuitState.HALF_OPEN:
            return snap.half_open_in_flight < self._config.half_open_max_calls
        return False

    async def allow_request(self, provider: str, model: str) -> bool:
        """Atomically reserve execution permission (consuming a half-open probe if needed)."""
        key = self._redis_key(provider, model)
        result = cast(
            list[object],
            await self._redis.eval(  # type: ignore[misc]
                _ALLOW_REQUEST_LUA,
                1,
                key,
                str(self._clock()),
                str(self._config.recovery_timeout_seconds),
                str(self._config.half_open_max_calls),
                str(self._ttl_seconds),
            ),
        )
        return int(str(result[0])) == 1

    async def record_success(self, provider: str, model: str) -> CircuitState:
        """Atomically record a successful call and close half-open recovery."""
        key = self._redis_key(provider, model)
        state_str = await self._redis.eval(  # type: ignore[misc]
            _RECORD_SUCCESS_LUA,
            1,
            key,
            str(self._config.half_open_max_calls),
            str(self._ttl_seconds),
        )
        return CircuitState(str(state_str))

    async def record_failure(self, provider: str, model: str, *, retryable: bool) -> CircuitState:
        """Atomically record an upstream failure; non-retryable errors do not trip."""
        key = self._redis_key(provider, model)
        state_str = await self._redis.eval(  # type: ignore[misc]
            _RECORD_FAILURE_LUA,
            1,
            key,
            str(self._clock()),
            str(self._config.failure_threshold),
            "1" if retryable else "0",
            str(self._ttl_seconds),
        )
        return CircuitState(str(state_str))

    async def reset(self, provider: str, model: str) -> None:
        """Clear stored breaker state for a specific (provider, model)."""
        await self._redis.delete(self._redis_key(provider, model))
