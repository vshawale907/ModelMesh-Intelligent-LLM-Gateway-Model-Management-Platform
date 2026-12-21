"""Exact Decimal token-cost calculation separating estimated cost from provider billing."""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from modelmesh.modules.usage.pricing import ModelPricingEntry

MICRO_USD_PER_USD = Decimal("1000000")
_ONE_THOUSAND = Decimal("1000")


@dataclass(frozen=True, slots=True)
class CostBreakdown:
    """Exact micro-USD cost breakdown distinguishing rate-card estimate vs actual billing."""

    input_tokens: int
    output_tokens: int
    total_tokens: int
    input_cost_micro_usd: int
    output_cost_micro_usd: int
    estimated_cost_micro_usd: int
    pricing_version: str
    actual_billed_micro_usd: int | None = None

    @property
    def estimated_cost_usd(self) -> Decimal:
        return Decimal(self.estimated_cost_micro_usd) / MICRO_USD_PER_USD


def _round_micro_usd(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def calculate_cost(
    *,
    pricing: ModelPricingEntry,
    input_tokens: int,
    output_tokens: int,
    actual_billed_micro_usd: int | None = None,
) -> CostBreakdown:
    """Compute exact integer micro-USD cost using Decimal math (never binary float)."""
    if input_tokens < 0 or output_tokens < 0:
        raise ValueError("Token counts must be non-negative.")
    if actual_billed_micro_usd is not None and actual_billed_micro_usd < 0:
        raise ValueError("Actual billed cost must be non-negative.")

    input_cost = _round_micro_usd(
        (Decimal(input_tokens) / _ONE_THOUSAND) * Decimal(pricing.input_cost_micro_usd_per_1k)
    )
    output_cost = _round_micro_usd(
        (Decimal(output_tokens) / _ONE_THOUSAND) * Decimal(pricing.output_cost_micro_usd_per_1k)
    )
    return CostBreakdown(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=input_tokens + output_tokens,
        input_cost_micro_usd=input_cost,
        output_cost_micro_usd=output_cost,
        estimated_cost_micro_usd=input_cost + output_cost,
        pricing_version=pricing.version,
        actual_billed_micro_usd=actual_billed_micro_usd,
    )


def estimate_prompt_tokens(texts: list[str]) -> int:
    """Conservative pre-flight token estimator (~4 chars/token + message framing overhead)."""
    if not texts:
        return 0
    total_chars = sum(len(text) for text in texts)
    return max(1, math.ceil(total_chars / 4)) + (4 * len(texts))


def estimate_max_request_cost_micro_usd(
    *,
    pricing: ModelPricingEntry,
    estimated_input_tokens: int,
    max_output_tokens: int,
) -> int:
    """Compute conservative upper-bound reservation cost prior to calling a provider."""
    breakdown = calculate_cost(
        pricing=pricing,
        input_tokens=max(0, estimated_input_tokens),
        output_tokens=max(0, max_output_tokens),
    )
    return breakdown.estimated_cost_micro_usd
