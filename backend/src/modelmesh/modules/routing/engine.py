"""Deterministic rule-based routing engine with tenant, capability, budget, and health gates.

This engine performs transparent, reproducible policy-based candidate selection —
it does NOT perform opaque or unbenchmarked AI/ML routing.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from modelmesh.modules.resilience.circuit_breaker import CircuitBreakerRegistry
from modelmesh.modules.routing.health import ModelHealthTracker
from modelmesh.modules.routing.schemas import (
    ModelCandidate,
    RoutingContext,
    RoutingDecision,
    RoutingPolicy,
    RoutingStrategy,
)


def _blended_cost_per_1k(candidate: ModelCandidate) -> Decimal:
    """Blended cost metric using exact Decimal arithmetic (input + output per 1k)."""
    return Decimal(candidate.input_cost_micro_usd_per_1k) + Decimal(
        candidate.output_cost_micro_usd_per_1k
    )


class RoutingEngine:
    """Filters and orders eligible model candidates according to a RoutingPolicy."""

    def __init__(
        self,
        candidates: Sequence[ModelCandidate],
        *,
        registered_providers: frozenset[str] | None = None,
        circuit_breakers: CircuitBreakerRegistry | None = None,
        health_tracker: ModelHealthTracker | None = None,
    ) -> None:
        self._candidates = list(candidates)
        self._registered_providers = (
            frozenset(p.lower() for p in registered_providers)
            if registered_providers is not None
            else None
        )
        self._breakers = circuit_breakers
        self._health = health_tracker or ModelHealthTracker()

    def _filter_candidate(
        self,
        candidate: ModelCandidate,
        *,
        policy: RoutingPolicy,
        context: RoutingContext,
    ) -> str | None:
        provider = candidate.provider.lower()

        if not candidate.is_enabled:
            return "model_disabled"
        if self._registered_providers is not None and provider not in self._registered_providers:
            return "provider_unavailable"
        if context.allowed_providers is not None and provider not in {
            p.lower() for p in context.allowed_providers
        }:
            return "org_provider_denied"
        if (
            candidate.allowed_org_ids is not None
            and context.organization_id is not None
            and context.organization_id not in candidate.allowed_org_ids
        ):
            return "org_model_denied"

        required_caps = policy.required_capabilities | context.required_capabilities
        if not required_caps.issubset(candidate.capabilities):
            return "missing_capability"

        if context.estimated_prompt_tokens > candidate.context_window:
            return "context_window_exceeded"

        if policy.max_cost_micro_usd_per_1k is not None:
            blended = _blended_cost_per_1k(candidate)
            if blended > Decimal(policy.max_cost_micro_usd_per_1k):
                return "exceeds_policy_cost_cap"

        if context.remaining_budget_micro_usd is not None:
            estimated_cost = candidate.estimate_min_cost_micro_usd(context.estimated_prompt_tokens)
            if estimated_cost > context.remaining_budget_micro_usd:
                return "insufficient_budget"

        if self._breakers is not None and not self._breakers.is_available(
            provider, candidate.model
        ):
            return "circuit_breaker_open"

        return None

    def _rank_candidates(
        self,
        eligible: list[ModelCandidate],
        *,
        policy: RoutingPolicy,
        context: RoutingContext,
    ) -> tuple[list[ModelCandidate], str]:
        effective_task = context.task_type or policy.task_type

        if policy.strategy == RoutingStrategy.EXPLICIT:
            matched = [
                c
                for c in eligible
                if (
                    policy.explicit_provider is None
                    or c.provider.lower() == policy.explicit_provider.lower()
                )
                and (policy.explicit_model is None or c.model == policy.explicit_model)
            ]
            matched.sort(key=lambda c: c.priority)
            return matched, "explicit_selection"

        if policy.strategy == RoutingStrategy.TASK_BASED and effective_task is not None:
            eligible.sort(key=lambda c: (0 if effective_task in c.task_tags else 1, c.priority))
            return eligible, f"task_based:{effective_task.value}"

        if policy.strategy == RoutingStrategy.COST_AWARE:
            eligible.sort(key=lambda c: (_blended_cost_per_1k(c), c.priority))
            return eligible, "cost_aware_lowest_blended_cost"

        if policy.strategy == RoutingStrategy.LATENCY_AWARE:

            def _latency_key(c: ModelCandidate) -> tuple[int, float, Decimal, int]:
                stats = self._health.stats(c.provider, c.model)
                if stats.ewma_latency_ms is None:
                    return (1, float("inf"), _blended_cost_per_1k(c), c.priority)
                return (0, stats.ewma_latency_ms, _blended_cost_per_1k(c), c.priority)

            eligible.sort(key=_latency_key)
            return eligible, "latency_aware_lowest_ewma"

        if policy.strategy == RoutingStrategy.HEALTH_AWARE:

            def _health_key(c: ModelCandidate) -> tuple[float, int, Decimal]:
                stats = self._health.stats(c.provider, c.model)
                return (stats.failure_rate, c.priority, _blended_cost_per_1k(c))

            eligible.sort(key=_health_key)
            return eligible, "health_aware_lowest_failure_rate"

        # AUTO: deterministic policy balance (health -> task match -> priority -> cost).
        def _auto_key(c: ModelCandidate) -> tuple[int, int, int, Decimal]:
            stats = self._health.stats(c.provider, c.model)
            unhealthy_penalty = 1 if stats.failure_rate >= 0.5 and stats.sample_count >= 2 else 0
            task_penalty = 0 if effective_task is not None and effective_task in c.task_tags else 1
            return (unhealthy_penalty, task_penalty, c.priority, _blended_cost_per_1k(c))

        eligible.sort(key=_auto_key)
        return eligible, "auto_balanced_policy"

    def select_candidates(
        self,
        *,
        policy: RoutingPolicy,
        context: RoutingContext | None = None,
    ) -> RoutingDecision:
        """Select and order eligible primary + fallback candidates deterministically."""
        ctx = context or RoutingContext()
        filtered_out: dict[str, str] = {}
        eligible: list[ModelCandidate] = []
        by_key: dict[str, ModelCandidate] = {}

        for candidate in self._candidates:
            reason = self._filter_candidate(candidate, policy=policy, context=ctx)
            if reason is not None:
                filtered_out[candidate.key] = reason
            else:
                eligible.append(candidate)
                by_key[candidate.key] = candidate

        ranked, selection_reason = self._rank_candidates(eligible, policy=policy, context=ctx)

        # Deduplicate while preserving configured explicit fallback_chain order.
        ordered: list[ModelCandidate] = []
        seen: set[str] = set()

        def _append_unique(item: ModelCandidate) -> None:
            if item.key not in seen:
                ordered.append(item)
                seen.add(item.key)

        for item in ranked:
            _append_unique(item)

        if policy.fallback_chain:
            for fb_provider, fb_model in policy.fallback_chain:
                fb_key = f"{fb_provider.lower()}:{fb_model}"
                if fb_key in by_key:
                    _append_unique(by_key[fb_key])
            selection_reason = f"{selection_reason}+fallback_chain"

        return RoutingDecision(
            strategy=policy.strategy,
            ordered_candidates=tuple(ordered),
            filtered_out=filtered_out,
            selection_reason=selection_reason,
        )
