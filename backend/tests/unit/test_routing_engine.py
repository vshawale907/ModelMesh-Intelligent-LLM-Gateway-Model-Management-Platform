"""Unit tests for deterministic RoutingEngine strategies and eligibility gates."""

from __future__ import annotations

import uuid

from modelmesh.modules.resilience.circuit_breaker import (
    CircuitBreakerConfig,
    CircuitBreakerRegistry,
)
from modelmesh.modules.routing.engine import RoutingEngine
from modelmesh.modules.routing.health import ModelHealthTracker
from modelmesh.modules.routing.schemas import (
    ModelCandidate,
    RoutingContext,
    RoutingPolicy,
    RoutingStrategy,
    TaskType,
)


def _catalog() -> list[ModelCandidate]:
    return [
        ModelCandidate(
            provider="openai",
            model="gpt-4o",
            context_window=128_000,
            input_cost_micro_usd_per_1k=2_500,
            output_cost_micro_usd_per_1k=10_000,
            capabilities=frozenset({"chat_completions", "tools", "json_mode"}),
            task_tags=frozenset({TaskType.CODING, TaskType.REASONING}),
            priority=10,
        ),
        ModelCandidate(
            provider="gemini",
            model="gemini-2.0-flash",
            context_window=1_000_000,
            input_cost_micro_usd_per_1k=100,
            output_cost_micro_usd_per_1k=400,
            capabilities=frozenset({"chat_completions", "json_mode"}),
            task_tags=frozenset({TaskType.SUMMARIZATION, TaskType.GENERAL}),
            priority=20,
        ),
        ModelCandidate(
            provider="ollama",
            model="llama3.2",
            context_window=16_000,
            input_cost_micro_usd_per_1k=0,
            output_cost_micro_usd_per_1k=0,
            capabilities=frozenset({"chat_completions"}),
            task_tags=frozenset({TaskType.CLASSIFICATION, TaskType.GENERAL}),
            priority=30,
        ),
    ]


def test_explicit_routing_with_ordered_fallback_chain() -> None:
    engine = RoutingEngine(_catalog())
    policy = RoutingPolicy(
        strategy=RoutingStrategy.EXPLICIT,
        explicit_provider="openai",
        explicit_model="gpt-4o",
        fallback_chain=(("gemini", "gemini-2.0-flash"), ("ollama", "llama3.2")),
    )
    decision = engine.select_candidates(policy=policy)
    assert [(c.provider, c.model) for c in decision.ordered_candidates] == [
        ("openai", "gpt-4o"),
        ("gemini", "gemini-2.0-flash"),
        ("ollama", "llama3.2"),
    ]


def test_cost_task_latency_and_health_aware_strategies() -> None:
    tracker = ModelHealthTracker(alpha=1.0)
    tracker.record_success("openai", "gpt-4o", latency_ms=500)
    tracker.record_success("gemini", "gemini-2.0-flash", latency_ms=120)
    tracker.record_failure("openai", "gpt-4o")
    tracker.record_failure("openai", "gpt-4o")

    engine = RoutingEngine(_catalog(), health_tracker=tracker)

    cost_decision = engine.select_candidates(
        policy=RoutingPolicy(strategy=RoutingStrategy.COST_AWARE)
    )
    assert cost_decision.ordered_candidates[0].provider == "ollama"

    task_decision = engine.select_candidates(
        policy=RoutingPolicy(strategy=RoutingStrategy.TASK_BASED, task_type=TaskType.CODING)
    )
    assert task_decision.ordered_candidates[0].provider == "openai"

    latency_decision = engine.select_candidates(
        policy=RoutingPolicy(strategy=RoutingStrategy.LATENCY_AWARE)
    )
    assert latency_decision.ordered_candidates[0].provider == "gemini"

    health_decision = engine.select_candidates(
        policy=RoutingPolicy(strategy=RoutingStrategy.HEALTH_AWARE)
    )
    assert health_decision.ordered_candidates[0].provider != "openai"


def test_filters_enforce_capabilities_context_budget_org_and_breaker() -> None:
    breakers = CircuitBreakerRegistry(CircuitBreakerConfig(failure_threshold=1))
    breakers.record_failure("gemini", "gemini-2.0-flash", retryable=True)

    org_id = uuid.uuid4()
    engine = RoutingEngine(
        _catalog(),
        circuit_breakers=breakers,
        registered_providers=frozenset({"openai", "gemini", "ollama"}),
    )
    decision = engine.select_candidates(
        policy=RoutingPolicy(
            strategy=RoutingStrategy.AUTO,
            required_capabilities=frozenset({"json_mode"}),
        ),
        context=RoutingContext(
            organization_id=org_id,
            estimated_prompt_tokens=20_000,
            remaining_budget_micro_usd=10_000,  # openai 20k input costs 50k -> filtered!
        ),
    )
    assert decision.ordered_candidates == ()
    assert decision.filtered_out["openai:gpt-4o"] == "insufficient_budget"
    assert decision.filtered_out["gemini:gemini-2.0-flash"] == "circuit_breaker_open"
    assert decision.filtered_out["ollama:llama3.2"] == "missing_capability"

    # Org provider allowlist check
    org_decision = engine.select_candidates(
        policy=RoutingPolicy(strategy=RoutingStrategy.AUTO),
        context=RoutingContext(allowed_providers=frozenset({"ollama"})),
    )
    assert [c.provider for c in org_decision.ordered_candidates] == ["ollama"]
