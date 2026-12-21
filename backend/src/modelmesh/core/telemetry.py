"""OpenTelemetry tracing and Prometheus metrics instrumentation (bounded cardinality)."""

from __future__ import annotations

import time
from collections.abc import Iterator, Mapping, MutableMapping
from contextlib import contextmanager
from typing import Any

from opentelemetry import trace
from opentelemetry.propagate import extract, inject
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor, SpanExporter
from opentelemetry.trace import Span, Status, StatusCode
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

# ---------------------------------------------------------------------------
# Prometheus Metrics (NO high-cardinality labels like request_id / user_id)
# ---------------------------------------------------------------------------

REQUESTS_TOTAL = Counter(
    "modelmesh_requests_total",
    "Total gateway inference requests.",
    ("provider", "model", "status", "fallback"),
)
REQUEST_DURATION_SECONDS = Histogram(
    "modelmesh_request_duration_seconds",
    "End-to-end gateway request latency in seconds.",
    ("provider", "model"),
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0),
)
PROVIDER_LATENCY_SECONDS = Histogram(
    "modelmesh_provider_latency_seconds",
    "Per-attempt upstream provider call latency in seconds.",
    ("provider", "model"),
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0),
)
PROVIDER_ATTEMPTS_TOTAL = Counter(
    "modelmesh_provider_attempts_total",
    "Total provider execution attempts.",
    ("provider", "model", "outcome", "error_class"),
)
PROVIDER_ERRORS_TOTAL = Counter(
    "modelmesh_provider_errors_total",
    "Total failed provider execution attempts.",
    ("provider", "model", "error_class"),
)
FALLBACK_ATTEMPTS_TOTAL = Counter(
    "modelmesh_fallback_attempts_total",
    "Total fallback transitions between providers.",
    ("from_provider", "to_provider"),
)
TOKENS_TOTAL = Counter(
    "modelmesh_tokens_total",
    "Total LLM tokens consumed.",
    ("provider", "model", "direction"),
)
COST_MICRO_USD_TOTAL = Counter(
    "modelmesh_cost_micro_usd_total",
    "Estimated LLM cost in integer micro-USD.",
    ("provider", "model"),
)
BUDGET_REJECTIONS_TOTAL = Counter(
    "modelmesh_budget_rejections_total",
    "Total requests rejected due to budget limits.",
    ("scope",),
)
RATE_LIMIT_HITS_TOTAL = Counter(
    "modelmesh_rate_limit_hits_total",
    "Total requests rejected by rate limiting.",
    ("scope", "metric"),
)
DB_OPERATION_DURATION_SECONDS = Histogram(
    "modelmesh_db_operation_duration_seconds",
    "Database operation latency in seconds.",
    ("operation",),
    buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0),
)
REDIS_OPERATION_DURATION_SECONDS = Histogram(
    "modelmesh_redis_operation_duration_seconds",
    "Redis operation latency in seconds.",
    ("operation",),
    buckets=(0.0005, 0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25),
)


def record_gateway_request(
    *,
    provider: str,
    model: str,
    status: str,
    fallback_used: bool,
    duration_seconds: float,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    estimated_cost_micro_usd: int = 0,
) -> None:
    REQUESTS_TOTAL.labels(
        provider=provider,
        model=model,
        status=status,
        fallback="true" if fallback_used else "false",
    ).inc()
    REQUEST_DURATION_SECONDS.labels(provider=provider, model=model).observe(
        max(0.0, duration_seconds)
    )
    if prompt_tokens > 0:
        TOKENS_TOTAL.labels(provider=provider, model=model, direction="input").inc(prompt_tokens)
    if completion_tokens > 0:
        TOKENS_TOTAL.labels(provider=provider, model=model, direction="output").inc(
            completion_tokens
        )
    if estimated_cost_micro_usd > 0:
        COST_MICRO_USD_TOTAL.labels(provider=provider, model=model).inc(estimated_cost_micro_usd)


def record_provider_attempt(
    *,
    provider: str,
    model: str,
    outcome: str,
    duration_seconds: float,
    error_class: str | None = None,
) -> None:
    err_label = error_class or "none"
    PROVIDER_LATENCY_SECONDS.labels(provider=provider, model=model).observe(
        max(0.0, duration_seconds)
    )
    PROVIDER_ATTEMPTS_TOTAL.labels(
        provider=provider,
        model=model,
        outcome=outcome,
        error_class=err_label,
    ).inc()
    if outcome != "success":
        PROVIDER_ERRORS_TOTAL.labels(
            provider=provider,
            model=model,
            error_class=err_label,
        ).inc()


def record_fallback(*, from_provider: str, to_provider: str) -> None:
    FALLBACK_ATTEMPTS_TOTAL.labels(from_provider=from_provider, to_provider=to_provider).inc()


def record_budget_rejection(*, scope: str) -> None:
    BUDGET_REJECTIONS_TOTAL.labels(scope=scope).inc()


def record_rate_limit_hit(*, scope: str, metric: str) -> None:
    RATE_LIMIT_HITS_TOTAL.labels(scope=scope, metric=metric).inc()


def render_prometheus_metrics() -> tuple[bytes, str]:
    """Return latest Prometheus text payload and content-type header."""
    return generate_latest(), CONTENT_TYPE_LATEST


# ---------------------------------------------------------------------------
# OpenTelemetry Tracing & Context Propagation
# ---------------------------------------------------------------------------

_TRACER_NAME = "modelmesh.gateway"


def configure_tracer_provider(
    *,
    service_name: str = "modelmesh-gateway",
    exporter: SpanExporter | None = None,
    use_simple_processor: bool = False,
) -> TracerProvider:
    """Create and configure a TracerProvider with optional custom or test exporter."""
    resource = Resource.create({"service.name": service_name})
    provider = TracerProvider(resource=resource)
    if exporter is not None:
        processor = (
            SimpleSpanProcessor(exporter) if use_simple_processor else BatchSpanProcessor(exporter)
        )
        provider.add_span_processor(processor)
    trace.set_tracer_provider(provider)
    return provider


def get_tracer(name: str = _TRACER_NAME) -> trace.Tracer:
    return trace.get_tracer(name)


def current_trace_id_hex() -> str | None:
    """Return the active 32-hex-char OpenTelemetry trace ID, or None if unsampled/inactive."""
    span = trace.get_current_span()
    ctx = span.get_span_context()
    if ctx is None or not ctx.is_valid:
        return None
    return f"{ctx.trace_id:032x}"


def extract_trace_context(headers: Mapping[str, str]) -> Any:
    """Extract W3C traceparent/tracestate context from inbound HTTP headers."""
    return extract(headers)


def inject_trace_context(headers: MutableMapping[str, str]) -> None:
    """Inject active W3C traceparent/tracestate context into outbound HTTP headers."""
    inject(headers)


@contextmanager
def trace_db_operation(operation: str) -> Iterator[Span]:
    """Trace and time a PostgreSQL database operation."""
    tracer = get_tracer("modelmesh.db")
    start = time.perf_counter()
    with tracer.start_as_current_span(f"db.{operation}") as span:
        span.set_attribute("db.system", "postgresql")
        span.set_attribute("db.operation", operation)
        try:
            yield span
        except Exception as exc:
            span.record_exception(exc)
            span.set_status(Status(StatusCode.ERROR, type(exc).__name__))
            raise
        finally:
            DB_OPERATION_DURATION_SECONDS.labels(operation=operation).observe(
                max(0.0, time.perf_counter() - start)
            )


@contextmanager
def trace_redis_operation(operation: str) -> Iterator[Span]:
    """Trace and time a Redis operation."""
    tracer = get_tracer("modelmesh.redis")
    start = time.perf_counter()
    with tracer.start_as_current_span(f"redis.{operation}") as span:
        span.set_attribute("db.system", "redis")
        span.set_attribute("db.operation", operation)
        try:
            yield span
        except Exception as exc:
            span.record_exception(exc)
            span.set_status(Status(StatusCode.ERROR, type(exc).__name__))
            raise
        finally:
            REDIS_OPERATION_DURATION_SECONDS.labels(operation=operation).observe(
                max(0.0, time.perf_counter() - start)
            )
