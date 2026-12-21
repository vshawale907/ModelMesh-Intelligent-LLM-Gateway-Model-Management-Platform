"""Attempt tracking, execution result DTOs, and routing/reliability metrics recorder."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Literal

from modelmesh.modules.routing.schemas import RoutingDecision
from modelmesh.providers.schemas import ProviderResponse

AttemptOutcome = Literal[
    "success",
    "retryable_error",
    "fatal_error",
    "timeout",
    "breaker_open",
]


@dataclass(frozen=True, slots=True)
class AttemptRecord:
    """Independent telemetry record for a single provider execution attempt."""

    attempt_number: int
    provider: str
    model: str
    outcome: AttemptOutcome
    latency_ms: int
    is_retry: bool
    is_fallback: bool
    http_status: int | None = None
    failure_category: str | None = None
    error_message_safe: str | None = None


@dataclass(frozen=True, slots=True)
class GatewayExecutionResult:
    """Full result and telemetry envelope for a policy-routed gateway request."""

    request_id: str
    response: ProviderResponse
    selected_provider: str
    selected_model: str
    attempt_count: int
    fallback_count: int
    total_latency_ms: int
    final_outcome: Literal["succeeded"]
    failure_category: str | None
    routing_decision: RoutingDecision
    attempts: tuple[AttemptRecord, ...]


@dataclass(frozen=True, slots=True)
class MetricsSnapshot:
    """Point-in-time snapshot of routing and reliability metrics."""

    total_requests: int
    succeeded_requests: int
    failed_requests: int
    total_attempts: int
    total_fallbacks: int
    total_latency_ms: int
    by_provider: dict[str, int] = field(default_factory=dict)
    by_model: dict[str, int] = field(default_factory=dict)
    by_failure_category: dict[str, int] = field(default_factory=dict)


class RoutingMetricsRecorder:
    """In-memory recorder for routing, attempt, fallback, latency, and outcome metrics."""

    def __init__(self) -> None:
        self._total_requests = 0
        self._succeeded_requests = 0
        self._failed_requests = 0
        self._total_attempts = 0
        self._total_fallbacks = 0
        self._total_latency_ms = 0
        self._by_provider: Counter[str] = Counter()
        self._by_model: Counter[str] = Counter()
        self._by_failure_category: Counter[str] = Counter()

    def record(
        self,
        *,
        selected_provider: str | None,
        selected_model: str | None,
        attempt_count: int,
        fallback_count: int,
        total_latency_ms: int,
        succeeded: bool,
        failure_category: str | None = None,
    ) -> None:
        self._total_requests += 1
        if succeeded:
            self._succeeded_requests += 1
        else:
            self._failed_requests += 1
        self._total_attempts += attempt_count
        self._total_fallbacks += fallback_count
        self._total_latency_ms += max(0, total_latency_ms)
        if selected_provider:
            self._by_provider[selected_provider] += 1
        if selected_model:
            self._by_model[selected_model] += 1
        if failure_category:
            self._by_failure_category[failure_category] += 1

    def snapshot(self) -> MetricsSnapshot:
        return MetricsSnapshot(
            total_requests=self._total_requests,
            succeeded_requests=self._succeeded_requests,
            failed_requests=self._failed_requests,
            total_attempts=self._total_attempts,
            total_fallbacks=self._total_fallbacks,
            total_latency_ms=self._total_latency_ms,
            by_provider=dict(self._by_provider),
            by_model=dict(self._by_model),
            by_failure_category=dict(self._by_failure_category),
        )
