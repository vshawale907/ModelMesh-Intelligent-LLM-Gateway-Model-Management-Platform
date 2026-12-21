"""Unit tests for RedisCircuitBreakerStore state transitions and Lua script contract."""

from __future__ import annotations

from typing import Any

import pytest

from modelmesh.modules.resilience.circuit_breaker import CircuitBreakerConfig, CircuitState
from modelmesh.modules.resilience.redis_circuit_breaker import RedisCircuitBreakerStore
from modelmesh.redis.client import RedisKeyBuilder


class _FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class _FakeBreakerRedis:
    """In-memory emulator matching the exact Redis Lua contract of RedisCircuitBreakerStore."""

    def __init__(self) -> None:
        self.hashes: dict[str, dict[str, str]] = {}
        self.ttls: dict[str, int] = {}

    async def hgetall(self, key: str) -> dict[str, str]:
        return dict(self.hashes.get(key, {}))

    async def delete(self, key: str) -> int:
        return 1 if self.hashes.pop(key, None) is not None else 0

    async def eval(self, script: str, numkeys: int, *args: Any) -> Any:
        assert numkeys == 1
        key = str(args[0])
        h = self.hashes.setdefault(key, {})

        if "local allowed = 0" in script:
            now = float(args[1])
            recovery_timeout = float(args[2])
            half_open_max = int(args[3])
            ttl = int(args[4])
            state = h.get("state", "closed")
            failures = int(h.get("failures", "0"))
            opened_at = float(h["opened_at"]) if "opened_at" in h else None
            in_flight = int(h.get("in_flight", "0"))

            if state == "open" and opened_at is not None and (now - opened_at) >= recovery_timeout:
                state = "half_open"
                in_flight = 0
                h.update({"state": state, "in_flight": "0", "successes": "0"})
                self.ttls[key] = ttl

            allowed = 0
            if state == "closed":
                allowed = 1
            elif state == "half_open" and in_flight < half_open_max:
                in_flight += 1
                allowed = 1
                h["in_flight"] = str(in_flight)
                self.ttls[key] = ttl
            return [
                allowed,
                state,
                str(failures),
                str(in_flight),
                str(opened_at) if opened_at is not None else "",
            ]

        if "local successes = tonumber(raw[3]) or 0" in script:
            half_open_max = int(args[1])
            ttl = int(args[2])
            state = h.get("state", "closed")
            in_flight = int(h.get("in_flight", "0"))
            successes = int(h.get("successes", "0"))
            if state == "half_open":
                in_flight = max(0, in_flight - 1)
                successes += 1
                if successes >= half_open_max:
                    state = "closed"
                    h.update(
                        {"state": "closed", "failures": "0", "in_flight": "0", "successes": "0"}
                    )
                    h.pop("opened_at", None)
                else:
                    h.update({"in_flight": str(in_flight), "successes": str(successes)})
            else:
                state = "closed"
                h.update({"state": "closed", "failures": "0", "in_flight": "0", "successes": "0"})
                h.pop("opened_at", None)
            self.ttls[key] = ttl
            return state

        now = float(args[1])
        threshold = int(args[2])
        retryable = int(args[3]) == 1
        ttl = int(args[4])
        state = h.get("state", "closed")
        failures = int(h.get("failures", "0"))
        in_flight = int(h.get("in_flight", "0"))
        if state == "half_open":
            in_flight = max(0, in_flight - 1)
            if retryable:
                state = "open"
                h.update(
                    {
                        "state": "open",
                        "opened_at": str(now),
                        "in_flight": "0",
                        "successes": "0",
                    }
                )
            else:
                h["in_flight"] = str(in_flight)
            self.ttls[key] = ttl
            return state
        if not retryable:
            return state
        failures += 1
        if failures >= threshold:
            state = "open"
            h.update(
                {
                    "state": "open",
                    "failures": str(failures),
                    "opened_at": str(now),
                    "in_flight": "0",
                    "successes": "0",
                }
            )
        else:
            h.update({"state": state, "failures": str(failures)})
        self.ttls[key] = ttl
        return state


def test_ttl_validation() -> None:
    with pytest.raises(ValueError, match="ttl_seconds"):
        RedisCircuitBreakerStore(_FakeBreakerRedis(), RedisKeyBuilder("mm"), ttl_seconds=10)  # type: ignore[arg-type]


async def test_circuit_opens_recovers_and_closes_across_workers() -> None:
    fake_redis = _FakeBreakerRedis()
    clock = _FakeClock()
    cfg = CircuitBreakerConfig(
        failure_threshold=2, recovery_timeout_seconds=30.0, half_open_max_calls=1
    )
    worker_a = RedisCircuitBreakerStore(fake_redis, RedisKeyBuilder("mm"), cfg, clock=clock)  # type: ignore[arg-type]
    worker_b = RedisCircuitBreakerStore(fake_redis, RedisKeyBuilder("mm"), cfg, clock=clock)  # type: ignore[arg-type]

    assert await worker_a.allow_request("openai", "gpt-4o-mini") is True
    assert (
        await worker_a.record_failure("openai", "gpt-4o-mini", retryable=False)
        == CircuitState.CLOSED
    )
    assert (
        await worker_a.record_failure("openai", "gpt-4o-mini", retryable=True)
        == CircuitState.CLOSED
    )
    # Second failure happens on worker B -> opens breaker globally.
    assert (
        await worker_b.record_failure("openai", "gpt-4o-mini", retryable=True) == CircuitState.OPEN
    )
    assert await worker_a.is_available("openai", "gpt-4o-mini") is False
    assert await worker_a.allow_request("openai", "gpt-4o-mini") is False

    # Cooldown elapses -> exactly one half-open probe allowed across both workers.
    clock.advance(30.0)
    assert await worker_a.allow_request("openai", "gpt-4o-mini") is True
    assert await worker_b.allow_request("openai", "gpt-4o-mini") is False

    # Probe succeeds -> circuit closes.
    assert await worker_a.record_success("openai", "gpt-4o-mini") == CircuitState.CLOSED
    snap = await worker_b.snapshot("openai", "gpt-4o-mini")
    assert snap.state == CircuitState.CLOSED
    assert snap.consecutive_failures == 0


async def test_half_open_probe_failure_reopens_breaker_and_reset_clears() -> None:
    fake_redis = _FakeBreakerRedis()
    clock = _FakeClock()
    cfg = CircuitBreakerConfig(
        failure_threshold=1, recovery_timeout_seconds=10.0, half_open_max_calls=1
    )
    store = RedisCircuitBreakerStore(fake_redis, RedisKeyBuilder("mm"), cfg, clock=clock)  # type: ignore[arg-type]

    assert (
        await store.record_failure("anthropic", "claude-3-5-haiku", retryable=True)
        == CircuitState.OPEN
    )
    clock.advance(12.0)
    assert await store.allow_request("anthropic", "claude-3-5-haiku") is True
    assert (
        await store.record_failure("anthropic", "claude-3-5-haiku", retryable=True)
        == CircuitState.OPEN
    )
    assert await store.is_available("anthropic", "claude-3-5-haiku") is False

    await store.reset("anthropic", "claude-3-5-haiku")
    assert await store.is_available("anthropic", "claude-3-5-haiku") is True
