"""End-to-end routing, retry, circuit breaker, and fallback tests."""

from __future__ import annotations

import random

import httpx
import pytest
from pydantic import SecretStr

from modelmesh.modules.gateway.service import AllProvidersFailedError, GatewayService
from modelmesh.modules.resilience.circuit_breaker import (
    CircuitBreakerConfig,
    CircuitBreakerRegistry,
    CircuitState,
)
from modelmesh.modules.routing.engine import RoutingEngine
from modelmesh.modules.routing.health import ModelHealthTracker
from modelmesh.modules.routing.schemas import (
    ModelCandidate,
    RoutingPolicy,
    RoutingStrategy,
)
from modelmesh.providers.base import ProviderConfig
from modelmesh.providers.gemini import GeminiProvider
from modelmesh.providers.mock import MockProvider, MockScenario
from modelmesh.providers.ollama import OllamaProvider
from modelmesh.providers.registry import ProviderRegistry
from modelmesh.providers.schemas import ChatMessage, ProviderRequest

_REQUEST = ProviderRequest(
    model="mock-primary",
    messages=[ChatMessage(role="user", content="Explain circuit breakers briefly.")],
)


def _candidates() -> list[ModelCandidate]:
    return [
        ModelCandidate(
            provider="mock",
            model="mock-primary",
            context_window=32_000,
            input_cost_micro_usd_per_1k=100,
            output_cost_micro_usd_per_1k=200,
            priority=1,
        ),
        ModelCandidate(
            provider="gemini",
            model="gemini-2.0-flash",
            context_window=1_000_000,
            input_cost_micro_usd_per_1k=100,
            output_cost_micro_usd_per_1k=400,
            priority=2,
        ),
        ModelCandidate(
            provider="ollama",
            model="llama3.2",
            context_window=16_000,
            input_cost_micro_usd_per_1k=0,
            output_cost_micro_usd_per_1k=0,
            priority=3,
        ),
    ]


async def test_mock_primary_failure_falls_back_to_gemini_adapter_and_tracks_attempts() -> None:
    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    def gemini_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "modelVersion": "gemini-2.0-flash",
                "candidates": [{"content": {"parts": [{"text": "Recovered via Gemini!"}]}}],
                "usageMetadata": {
                    "promptTokenCount": 5,
                    "candidatesTokenCount": 4,
                    "totalTokenCount": 9,
                },
            },
        )

    mock_primary = MockProvider(
        scenarios=[MockScenario.SERVER_ERROR, MockScenario.RATE_LIMIT],
        rate_limit_retry_after_seconds=3,
    )
    gemini = GeminiProvider(
        ProviderConfig(
            base_url="https://generativelanguage.googleapis.com/v1beta",
            api_key=SecretStr("test-gemini-key"),
        ),
        client=httpx.AsyncClient(transport=httpx.MockTransport(gemini_handler)),
    )

    registry = ProviderRegistry()
    registry.register(mock_primary)
    registry.register(gemini)
    breakers = CircuitBreakerRegistry(CircuitBreakerConfig(failure_threshold=2))
    health = ModelHealthTracker()
    engine = RoutingEngine(
        _candidates(),
        registered_providers=frozenset(registry.list_names()),
        circuit_breakers=breakers,
        health_tracker=health,
    )
    gateway = GatewayService(
        registry,
        routing_engine=engine,
        circuit_breakers=breakers,
        health_tracker=health,
        sleep_fn=fake_sleep,
        rng=random.Random(7),  # noqa: S311 - deterministic seed for fallback test
    )
    policy = RoutingPolicy(
        strategy=RoutingStrategy.EXPLICIT,
        explicit_provider="mock",
        explicit_model="mock-primary",
        fallback_chain=(("gemini", "gemini-2.0-flash"),),
        retry_max_attempts=1,
    )

    result = await gateway.execute_with_policy(
        request=_REQUEST,
        policy=policy,
        request_id="req_fallback_demo_001",
    )

    assert result.request_id == "req_fallback_demo_001"
    assert result.selected_provider == "gemini"
    assert result.selected_model == "gemini-2.0-flash"
    assert result.response.content == "Recovered via Gemini!"
    assert result.attempt_count == 3  # 2 mock attempts (1 initial + 1 retry) + 1 gemini success
    assert result.fallback_count == 1
    assert [a.outcome for a in result.attempts] == [
        "retryable_error",
        "retryable_error",
        "success",
    ]
    assert result.attempts[1].is_retry is True
    assert result.attempts[2].is_fallback is True
    assert breakers.snapshot("mock", "mock-primary").state == CircuitState.OPEN
    assert len(sleeps) == 1

    snap = gateway.metrics.snapshot()
    assert snap.succeeded_requests == 1
    assert snap.total_fallbacks == 1
    assert snap.total_attempts == 3
    assert snap.by_provider == {"gemini": 1}


async def test_all_providers_failing_and_non_retryable_auth_error() -> None:
    async def no_sleep(_delay: float) -> None:
        return None

    mock_primary = MockProvider(scenario=MockScenario.AUTH_ERROR)

    def ollama_fail(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "down"})

    ollama = OllamaProvider(
        ProviderConfig(base_url="http://localhost:11434"),
        client=httpx.AsyncClient(transport=httpx.MockTransport(ollama_fail)),
    )

    registry = ProviderRegistry()
    registry.register(mock_primary)
    registry.register(ollama)
    engine = RoutingEngine(
        _candidates(),
        registered_providers=frozenset(registry.list_names()),
    )
    gateway = GatewayService(registry, routing_engine=engine, sleep_fn=no_sleep)
    policy = RoutingPolicy(
        strategy=RoutingStrategy.EXPLICIT,
        explicit_provider="mock",
        explicit_model="mock-primary",
        fallback_chain=(("ollama", "llama3.2"),),
        retry_max_attempts=2,
    )

    with pytest.raises(AllProvidersFailedError) as exc_info:
        await gateway.execute_with_policy(request=_REQUEST, policy=policy)

    # Auth error on mock was NOT retried (1 attempt only); Ollama retried max_attempts (3 total).
    assert mock_primary.call_count == 1
    assert len(exc_info.value.attempts) == 4
    assert exc_info.value.attempts[0].failure_category == "auth_error"
    assert exc_info.value.attempts[0].is_retry is False
    assert gateway.metrics.snapshot().failed_requests == 1


async def test_provider_recovery_after_circuit_cooldown() -> None:
    now = 0.0

    async def no_sleep(_delay: float) -> None:
        return None

    mock = MockProvider(
        scenarios=[MockScenario.TIMEOUT, MockScenario.SUCCESS],
        response_text="recovered after cooldown",
    )
    registry = ProviderRegistry()
    registry.register(mock)
    breakers = CircuitBreakerRegistry(
        CircuitBreakerConfig(failure_threshold=1, recovery_timeout_seconds=10.0),
        clock=lambda: now,
    )
    engine = RoutingEngine(
        _candidates(),
        registered_providers=frozenset({"mock"}),
        circuit_breakers=breakers,
    )
    gateway = GatewayService(
        registry,
        routing_engine=engine,
        circuit_breakers=breakers,
        sleep_fn=no_sleep,
    )
    policy = RoutingPolicy(
        strategy=RoutingStrategy.EXPLICIT,
        explicit_provider="mock",
        explicit_model="mock-primary",
        retry_max_attempts=0,
    )

    # First call fails and opens breaker
    with pytest.raises(AllProvidersFailedError):
        await gateway.execute_with_policy(request=_REQUEST, policy=policy)
    assert breakers.snapshot("mock", "mock-primary").state == CircuitState.OPEN

    # Before cooldown elapsed: no eligible candidates
    now = 5.0
    with pytest.raises(Exception, match="No eligible LLM provider"):
        await gateway.execute_with_policy(request=_REQUEST, policy=policy)

    # After cooldown elapsed: half-open probe succeeds and closes breaker
    now = 11.0
    recovered = await gateway.execute_with_policy(request=_REQUEST, policy=policy)
    assert recovered.response.content == "recovered after cooldown"
    assert breakers.snapshot("mock", "mock-primary").state == CircuitState.CLOSED
