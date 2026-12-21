"""Unit tests for ResilienceCoordinator switching between memory and distributed Redis."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from modelmesh.modules.gateway.service import GatewayService
from modelmesh.modules.resilience.circuit_breaker import CircuitBreakerRegistry, CircuitState
from modelmesh.modules.resilience.coordinator import ResilienceCoordinator
from modelmesh.modules.routing.engine import RoutingEngine
from modelmesh.modules.routing.health import ModelHealthTracker, ModelTelemetryStats
from modelmesh.modules.routing.schemas import ModelCandidate, RoutingPolicy, RoutingStrategy
from modelmesh.providers.mock import MockProvider
from modelmesh.providers.registry import ProviderRegistry
from modelmesh.providers.schemas import ChatMessage, ProviderRequest


async def test_coordinator_defaults_to_in_memory_registries() -> None:
    breakers = CircuitBreakerRegistry()
    health = ModelHealthTracker()
    coord = ResilienceCoordinator(memory_breakers=breakers, memory_health=health)

    assert coord.is_distributed is False
    assert await coord.allow_request("mock", "mock-1") is True
    assert await coord.record_success("mock", "mock-1", latency_ms=25) == CircuitState.CLOSED
    stats = await coord.health_stats("mock", "mock-1")
    assert stats.sample_count == 1
    assert stats.ewma_latency_ms == 25.0


async def test_coordinator_delegates_to_redis_and_integrates_with_gateway() -> None:
    redis_breakers = MagicMock()
    redis_breakers.allow_request = AsyncMock(return_value=True)
    redis_breakers.record_success = AsyncMock(return_value=CircuitState.CLOSED)
    redis_breakers.record_failure = AsyncMock(return_value=CircuitState.OPEN)

    redis_health = MagicMock()
    redis_health.record_success = AsyncMock(
        return_value=ModelTelemetryStats(ewma_latency_ms=10.0, sample_count=1, failure_rate=0.0)
    )
    redis_health.record_failure = AsyncMock(return_value=None)
    redis_health.stats = AsyncMock(
        return_value=ModelTelemetryStats(ewma_latency_ms=10.0, sample_count=1, failure_rate=0.0)
    )

    coord = ResilienceCoordinator(
        memory_breakers=CircuitBreakerRegistry(),
        memory_health=ModelHealthTracker(),
        redis_breakers=redis_breakers,
        redis_health=redis_health,
    )
    assert coord.is_distributed is True

    registry = ProviderRegistry()
    registry.register(MockProvider(response_text="Distributed OK"))
    engine = RoutingEngine(
        [
            ModelCandidate(
                provider="mock",
                model="mock-gpt-4o-mini",
                context_window=8192,
            )
        ],
        registered_providers=frozenset({"mock"}),
    )
    gateway = GatewayService(
        registry,
        routing_engine=engine,
        resilience_coordinator=coord,
    )

    res = await gateway.execute_with_policy(
        request=ProviderRequest(
            model="auto",
            messages=[ChatMessage(role="user", content="Ping")],
        ),
        policy=RoutingPolicy(name="test", strategy=RoutingStrategy.AUTO),
    )
    assert res.response.content == "Distributed OK"
    redis_breakers.allow_request.assert_awaited_once_with("mock", "mock-gpt-4o-mini")
    redis_breakers.record_success.assert_awaited_once_with("mock", "mock-gpt-4o-mini")
    redis_health.record_success.assert_awaited_once()
