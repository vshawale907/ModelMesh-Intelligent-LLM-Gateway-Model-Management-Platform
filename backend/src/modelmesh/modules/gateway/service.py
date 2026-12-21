"""Gateway orchestration service combining routing, retries, circuit breakers, and fallback."""

from __future__ import annotations

import asyncio
import random
import time
import uuid
from collections.abc import Awaitable, Callable

from modelmesh.core.exceptions import ServiceUnavailableError
from modelmesh.core.telemetry import (
    get_tracer,
    record_fallback,
    record_gateway_request,
    record_provider_attempt,
)
from modelmesh.modules.resilience.circuit_breaker import CircuitBreakerRegistry
from modelmesh.modules.resilience.coordinator import ResilienceCoordinator
from modelmesh.modules.resilience.metrics import (
    AttemptOutcome,
    AttemptRecord,
    GatewayExecutionResult,
    RoutingMetricsRecorder,
)
from modelmesh.modules.resilience.retry import RetryPolicy
from modelmesh.modules.routing.engine import RoutingEngine
from modelmesh.modules.routing.health import ModelHealthTracker
from modelmesh.modules.routing.schemas import RoutingContext, RoutingPolicy
from modelmesh.providers.exceptions import (
    ProviderAuthenticationError,
    ProviderBadRequestError,
    ProviderConfigurationError,
    ProviderError,
    ProviderRateLimitError,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from modelmesh.providers.registry import ProviderRegistry
from modelmesh.providers.schemas import ProviderHealth, ProviderRequest, ProviderResponse

SleepFn = Callable[[float], Awaitable[None]]


def _classify_failure(error: ProviderError) -> tuple[AttemptOutcome, str]:
    if isinstance(error, ProviderTimeoutError):
        return "timeout", "timeout"
    if isinstance(error, ProviderRateLimitError):
        return "retryable_error", "rate_limit"
    if isinstance(error, ProviderUnavailableError):
        return "retryable_error", "provider_unavailable"
    if isinstance(error, ProviderAuthenticationError):
        return "fatal_error", "auth_error"
    if isinstance(error, ProviderBadRequestError):
        return "fatal_error", "bad_request"
    if isinstance(error, ProviderConfigurationError):
        return "fatal_error", "configuration_error"
    if isinstance(error, ProviderResponseError):
        return "fatal_error", "malformed_response"
    return ("retryable_error" if error.retryable else "fatal_error"), error.code


class AllProvidersFailedError(ServiceUnavailableError):
    """Raised when every eligible candidate in a routing/fallback chain fails."""

    code = "all_providers_failed"
    http_status = 503

    def __init__(
        self,
        *,
        request_id: str,
        attempts: tuple[AttemptRecord, ...],
        last_error: ProviderError | None = None,
    ) -> None:
        self.request_id = request_id
        self.attempts = attempts
        self.last_error = last_error
        super().__init__(
            "All eligible LLM providers failed to fulfill the request.",
            details={
                "request_id": request_id,
                "attempt_count": len(attempts),
                "last_failure_category": attempts[-1].failure_category if attempts else None,
            },
        )


class GatewayService:
    """Dispatches requests directly or via deterministic policy routing and resilience."""

    def __init__(
        self,
        provider_registry: ProviderRegistry,
        *,
        routing_engine: RoutingEngine | None = None,
        circuit_breakers: CircuitBreakerRegistry | None = None,
        health_tracker: ModelHealthTracker | None = None,
        resilience_coordinator: ResilienceCoordinator | None = None,
        metrics: RoutingMetricsRecorder | None = None,
        sleep_fn: SleepFn = asyncio.sleep,
        rng: random.Random | None = None,
    ) -> None:
        self._registry = provider_registry
        self._routing = routing_engine
        self._breakers = circuit_breakers or CircuitBreakerRegistry()
        self._health = health_tracker or ModelHealthTracker()
        self._resilience = resilience_coordinator or ResilienceCoordinator(
            memory_breakers=self._breakers,
            memory_health=self._health,
        )
        self._metrics = metrics or RoutingMetricsRecorder()
        self._sleep = sleep_fn
        self._rng = rng

    @property
    def circuit_breakers(self) -> CircuitBreakerRegistry:
        return self._breakers

    @property
    def health_tracker(self) -> ModelHealthTracker:
        return self._health

    @property
    def metrics(self) -> RoutingMetricsRecorder:
        return self._metrics

    async def chat_completion(
        self,
        *,
        provider_name: str,
        request: ProviderRequest,
    ) -> ProviderResponse:
        """Direct single-provider dispatch (no retries or automatic fallback)."""
        provider = self._registry.get(provider_name)
        return await provider.chat_completion(request)

    async def execute_with_policy(
        self,
        *,
        request: ProviderRequest,
        policy: RoutingPolicy,
        context: RoutingContext | None = None,
        request_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> GatewayExecutionResult:
        """Execute a completion using policy routing, bounded retries, breaker, and fallback."""
        if self._routing is None:
            raise RuntimeError("RoutingEngine is required for execute_with_policy().")

        logical_req_id = request_id or f"req_{uuid.uuid4().hex}"
        overall_start = time.monotonic()
        deadline_at = overall_start + policy.request_deadline_seconds
        tracer = get_tracer("modelmesh.gateway")

        with tracer.start_as_current_span("gateway.request") as root_span:
            root_span.set_attribute("modelmesh.request_id", logical_req_id)
            root_span.set_attribute("modelmesh.routing.strategy", policy.strategy.value)
            with tracer.start_as_current_span("routing.select") as route_span:
                decision = self._routing.select_candidates(policy=policy, context=context)
                route_span.set_attribute(
                    "modelmesh.routing.candidate_count",
                    len(decision.ordered_candidates),
                )
                route_span.set_attribute(
                    "modelmesh.routing.reason",
                    decision.selection_reason,
                )

            if not decision.ordered_candidates:
                total_ms = max(0, round((time.monotonic() - overall_start) * 1000))
                self._metrics.record(
                    selected_provider=None,
                    selected_model=None,
                    attempt_count=0,
                    fallback_count=0,
                    total_latency_ms=total_ms,
                    succeeded=False,
                    failure_category="no_eligible_candidates",
                )
                record_gateway_request(
                    provider="none",
                    model=request.model,
                    status="rejected",
                    fallback_used=False,
                    duration_seconds=total_ms / 1000.0,
                )
                raise ServiceUnavailableError(
                    "No eligible LLM provider matched the routing policy and request constraints.",
                    code="no_eligible_providers",
                    details={
                        "request_id": logical_req_id,
                        "strategy": policy.strategy.value,
                        "filtered_out": decision.filtered_out,
                    },
                )

            retry_policy = RetryPolicy(
                max_retries=policy.retry_max_attempts,
                base_delay_seconds=policy.retry_base_delay_seconds,
                max_delay_seconds=policy.retry_max_delay_seconds,
            )
            attempts: list[AttemptRecord] = []
            last_error: ProviderError | None = None
            last_failure_category: str | None = None
            fallback_count = 0
            previous_provider: str | None = None

            for candidate_idx, candidate in enumerate(decision.ordered_candidates):
                is_fallback = candidate_idx > 0
                if is_fallback:
                    fallback_count += 1
                    if previous_provider is not None:
                        record_fallback(
                            from_provider=previous_provider,
                            to_provider=candidate.provider,
                        )
                previous_provider = candidate.provider

                provider = self._registry.get(candidate.provider)
                for retry_idx in range(retry_policy.max_retries + 1):
                    remaining = deadline_at - time.monotonic()
                    if remaining <= 0:
                        last_failure_category = "deadline_exceeded"
                        break

                    if not await self._resilience.allow_request(
                        candidate.provider, candidate.model
                    ):
                        record_provider_attempt(
                            provider=candidate.provider,
                            model=candidate.model,
                            outcome="breaker_open",
                            duration_seconds=0.0,
                            error_class="circuit_breaker_open",
                        )
                        attempts.append(
                            AttemptRecord(
                                attempt_number=len(attempts) + 1,
                                provider=candidate.provider,
                                model=candidate.model,
                                outcome="breaker_open",
                                latency_ms=0,
                                is_retry=retry_idx > 0,
                                is_fallback=is_fallback,
                                failure_category="circuit_breaker_open",
                                error_message_safe="Circuit breaker is open for this model.",
                            )
                        )
                        last_failure_category = "circuit_breaker_open"
                        break

                    call_timeout = (
                        min(request.timeout_seconds, remaining)
                        if request.timeout_seconds is not None
                        else remaining
                    )
                    effective_request = request.model_copy(
                        update={"model": candidate.model, "timeout_seconds": call_timeout}
                    )
                    attempt_start = time.monotonic()
                    with tracer.start_as_current_span("provider.attempt") as attempt_span:
                        attempt_span.set_attribute("modelmesh.request_id", logical_req_id)
                        attempt_span.set_attribute("modelmesh.provider", candidate.provider)
                        attempt_span.set_attribute("modelmesh.model", candidate.model)
                        attempt_span.set_attribute("modelmesh.attempt_number", len(attempts) + 1)
                        attempt_span.set_attribute("modelmesh.is_retry", retry_idx > 0)
                        attempt_span.set_attribute("modelmesh.is_fallback", is_fallback)
                        try:
                            response = await provider.chat_completion(effective_request)
                        except ProviderError as exc:
                            attempt_ms = max(0, round((time.monotonic() - attempt_start) * 1000))
                            outcome, category = _classify_failure(exc)
                            last_error = exc
                            last_failure_category = category
                            attempt_span.set_attribute("modelmesh.outcome", outcome)
                            attempt_span.set_attribute("modelmesh.failure_category", category)
                            record_provider_attempt(
                                provider=candidate.provider,
                                model=candidate.model,
                                outcome=outcome,
                                duration_seconds=attempt_ms / 1000.0,
                                error_class=category,
                            )

                            await self._resilience.record_failure(
                                candidate.provider,
                                candidate.model,
                                retryable=exc.retryable,
                            )
                            attempts.append(
                                AttemptRecord(
                                    attempt_number=len(attempts) + 1,
                                    provider=candidate.provider,
                                    model=candidate.model,
                                    outcome=outcome,
                                    latency_ms=attempt_ms,
                                    is_retry=retry_idx > 0,
                                    is_fallback=is_fallback,
                                    http_status=exc.upstream_status,
                                    failure_category=category,
                                    error_message_safe=exc.message,
                                )
                            )

                            if not exc.retryable:
                                break
                            if not retry_policy.should_retry(exc, retry_index=retry_idx):
                                break

                            delay = retry_policy.compute_delay(
                                retry_index=retry_idx,
                                retry_after_seconds=exc.retry_after_seconds,
                                remaining_deadline_seconds=deadline_at - time.monotonic(),
                                rng=self._rng,
                            )
                            if delay > 0:
                                await self._sleep(delay)
                            continue

                        attempt_ms = max(0, round((time.monotonic() - attempt_start) * 1000))
                        attempt_span.set_attribute("modelmesh.outcome", "success")
                        record_provider_attempt(
                            provider=candidate.provider,
                            model=candidate.model,
                            outcome="success",
                            duration_seconds=attempt_ms / 1000.0,
                        )
                        await self._resilience.record_success(
                            candidate.provider,
                            candidate.model,
                            latency_ms=attempt_ms,
                        )
                        attempts.append(
                            AttemptRecord(
                                attempt_number=len(attempts) + 1,
                                provider=candidate.provider,
                                model=candidate.model,
                                outcome="success",
                                latency_ms=attempt_ms,
                                is_retry=retry_idx > 0,
                                is_fallback=is_fallback,
                                http_status=200,
                            )
                        )
                        total_ms = max(0, round((time.monotonic() - overall_start) * 1000))
                        self._metrics.record(
                            selected_provider=candidate.provider,
                            selected_model=candidate.model,
                            attempt_count=len(attempts),
                            fallback_count=fallback_count,
                            total_latency_ms=total_ms,
                            succeeded=True,
                        )
                        record_gateway_request(
                            provider=candidate.provider,
                            model=candidate.model,
                            status="succeeded",
                            fallback_used=fallback_count > 0,
                            duration_seconds=total_ms / 1000.0,
                            prompt_tokens=(response.usage.prompt_tokens if response.usage else 0),
                            completion_tokens=(
                                response.usage.completion_tokens if response.usage else 0
                            ),
                        )
                        root_span.set_attribute("modelmesh.final_provider", candidate.provider)
                        root_span.set_attribute("modelmesh.final_model", candidate.model)
                        root_span.set_attribute("modelmesh.fallback_used", fallback_count > 0)
                        _ = idempotency_key
                        return GatewayExecutionResult(
                            request_id=logical_req_id,
                            response=response,
                            selected_provider=candidate.provider,
                            selected_model=candidate.model,
                            attempt_count=len(attempts),
                            fallback_count=fallback_count,
                            total_latency_ms=total_ms,
                            final_outcome="succeeded",
                            failure_category=None,
                            routing_decision=decision,
                            attempts=tuple(attempts),
                        )

                if isinstance(last_error, ProviderBadRequestError):
                    break

            total_ms = max(0, round((time.monotonic() - overall_start) * 1000))
            self._metrics.record(
                selected_provider=None,
                selected_model=None,
                attempt_count=len(attempts),
                fallback_count=fallback_count,
                total_latency_ms=total_ms,
                succeeded=False,
                failure_category=last_failure_category,
            )
            record_gateway_request(
                provider=previous_provider or "none",
                model=request.model,
                status="failed",
                fallback_used=fallback_count > 0,
                duration_seconds=total_ms / 1000.0,
            )
            raise AllProvidersFailedError(
                request_id=logical_req_id,
                attempts=tuple(attempts),
                last_error=last_error,
            )

    async def check_providers_health(self) -> dict[str, ProviderHealth]:
        return await self._registry.health_check_all()

    def list_providers(self) -> list[str]:
        return self._registry.list_names()
