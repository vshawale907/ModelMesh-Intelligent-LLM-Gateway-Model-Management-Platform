"""Unit tests for OpenTelemetry spans, context propagation, and Prometheus metrics."""

from __future__ import annotations

from httpx import AsyncClient
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from modelmesh.core.telemetry import (
    configure_tracer_provider,
    current_trace_id_hex,
    extract_trace_context,
    inject_trace_context,
    record_budget_rejection,
    record_fallback,
    record_gateway_request,
    record_provider_attempt,
    trace_db_operation,
    trace_redis_operation,
)
from modelmesh.modules.gateway.service import GatewayService
from modelmesh.modules.routing.engine import RoutingEngine
from modelmesh.modules.routing.schemas import (
    ModelCandidate,
    RoutingPolicy,
    RoutingStrategy,
)
from modelmesh.providers.mock import MockProvider, MockScenario
from modelmesh.providers.registry import ProviderRegistry
from modelmesh.providers.schemas import ChatMessage, ProviderRequest


async def test_gateway_emits_correlated_otel_spans_and_db_redis_spans() -> None:
    exporter = InMemorySpanExporter()
    configure_tracer_provider(
        service_name="modelmesh-test",
        exporter=exporter,
        use_simple_processor=True,
    )

    failing = MockProvider(scenario=MockScenario.SERVER_ERROR)
    healthy = MockProvider(scenario=MockScenario.SUCCESS, response_text="backup ok")
    healthy.name = "backup"

    registry = ProviderRegistry()
    registry.register(failing)
    registry.register(healthy)
    candidates = [
        ModelCandidate(provider="mock", model="m1", context_window=8192, priority=1),
        ModelCandidate(provider="backup", model="b1", context_window=8192, priority=2),
    ]
    gateway = GatewayService(
        registry,
        routing_engine=RoutingEngine(
            candidates, registered_providers=frozenset({"mock", "backup"})
        ),
    )

    with trace_db_operation("reserve_budget"), trace_redis_operation("rate_limit_check"):
        result = await gateway.execute_with_policy(
            request=ProviderRequest(
                model="m1",
                messages=[ChatMessage(role="user", content="Trace me")],
            ),
            policy=RoutingPolicy(
                strategy=RoutingStrategy.EXPLICIT,
                explicit_provider="mock",
                explicit_model="m1",
                fallback_chain=(("backup", "b1"),),
                retry_max_attempts=0,
            ),
            request_id="req_trace_test_1",
        )
        outbound_headers: dict[str, str] = {}
        inject_trace_context(outbound_headers)
        assert "traceparent" in outbound_headers
        assert current_trace_id_hex() is not None
        extracted = extract_trace_context(outbound_headers)
        assert extracted is not None

    assert result.selected_provider == "backup"
    spans = exporter.get_finished_spans()
    names = {s.name for s in spans}
    assert {
        "db.reserve_budget",
        "redis.rate_limit_check",
        "gateway.request",
        "routing.select",
        "provider.attempt",
    }.issubset(names)

    # All spans share the exact same trace ID across gateway + provider attempts
    trace_ids = {s.context.trace_id for s in spans if s.context is not None}
    assert len(trace_ids) == 1


async def test_prometheus_metrics_endpoint_exposes_required_series(
    api_client: AsyncClient,
) -> None:
    record_gateway_request(
        provider="mock",
        model="mock-gpt-4o-mini",
        status="succeeded",
        fallback_used=True,
        duration_seconds=0.125,
        prompt_tokens=10,
        completion_tokens=20,
        estimated_cost_micro_usd=14,
    )
    record_provider_attempt(
        provider="mock",
        model="mock-gpt-4o-mini",
        outcome="retryable_error",
        duration_seconds=0.05,
        error_class="rate_limit",
    )
    record_fallback(from_provider="openai", to_provider="gemini")
    record_budget_rejection(scope="organization")

    resp = await api_client.get("/metrics")
    assert resp.status_code == 200
    body = resp.text
    for metric_name in (
        "modelmesh_requests_total",
        "modelmesh_request_duration_seconds",
        "modelmesh_provider_latency_seconds",
        "modelmesh_provider_attempts_total",
        "modelmesh_provider_errors_total",
        "modelmesh_fallback_attempts_total",
        "modelmesh_tokens_total",
        "modelmesh_cost_micro_usd_total",
        "modelmesh_budget_rejections_total",
        "modelmesh_db_operation_duration_seconds",
        "modelmesh_redis_operation_duration_seconds",
    ):
        assert metric_name in body
