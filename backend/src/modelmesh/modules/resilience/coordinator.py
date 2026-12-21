"""Unified async facade over in-memory or Redis-backed circuit breaker & health state."""

from __future__ import annotations

from modelmesh.modules.resilience.circuit_breaker import (
    CircuitBreakerRegistry,
    CircuitState,
)
from modelmesh.modules.resilience.redis_circuit_breaker import RedisCircuitBreakerStore
from modelmesh.modules.routing.health import ModelHealthTracker, ModelTelemetryStats


class ResilienceCoordinator:
    """Routes resilience operations to either process-local memory or distributed Redis.

    Defaults to the in-memory registries for single-worker dev/testing and switches
    to atomic Redis Lua stores when DISTRIBUTED_RESILIENCE_BACKEND=redis.
    """

    def __init__(
        self,
        *,
        memory_breakers: CircuitBreakerRegistry,
        memory_health: ModelHealthTracker,
        redis_breakers: RedisCircuitBreakerStore | None = None,
        redis_health: object | None = None,
    ) -> None:
        self._memory_breakers = memory_breakers
        self._memory_health = memory_health
        self._redis_breakers = redis_breakers
        self._redis_health = redis_health

    @property
    def is_distributed(self) -> bool:
        return self._redis_breakers is not None and self._redis_health is not None

    @property
    def memory_breakers(self) -> CircuitBreakerRegistry:
        return self._memory_breakers

    @property
    def memory_health(self) -> ModelHealthTracker:
        return self._memory_health

    async def allow_request(self, provider: str, model: str) -> bool:
        if self._redis_breakers is not None:
            return await self._redis_breakers.allow_request(provider, model)
        return self._memory_breakers.allow_request(provider, model)

    async def record_success(self, provider: str, model: str, *, latency_ms: int) -> CircuitState:
        if self._redis_breakers is not None:
            state = await self._redis_breakers.record_success(provider, model)
        else:
            state = self._memory_breakers.record_success(provider, model)

        if self._redis_health is not None:
            # Typed dynamically to avoid circular import between resilience and routing.
            await self._redis_health.record_success(provider, model, latency_ms=latency_ms)  # type: ignore[attr-defined]
        else:
            self._memory_health.record_success(provider, model, latency_ms=latency_ms)
        return state

    async def record_failure(self, provider: str, model: str, *, retryable: bool) -> CircuitState:
        if self._redis_breakers is not None:
            state = await self._redis_breakers.record_failure(provider, model, retryable=retryable)
        else:
            state = self._memory_breakers.record_failure(provider, model, retryable=retryable)

        if self._redis_health is not None:
            await self._redis_health.record_failure(provider, model)  # type: ignore[attr-defined]
        else:
            self._memory_health.record_failure(provider, model)
        return state

    async def health_stats(self, provider: str, model: str) -> ModelTelemetryStats:
        if self._redis_health is not None:
            res: ModelTelemetryStats = await self._redis_health.stats(provider, model)  # type: ignore[attr-defined]
            return res
        return self._memory_health.stats(provider, model)
