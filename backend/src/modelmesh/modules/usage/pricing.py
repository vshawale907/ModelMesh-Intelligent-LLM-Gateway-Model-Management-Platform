"""Versioned model pricing configuration (kept completely outside provider adapters)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from modelmesh.core.exceptions import NotFoundError


@dataclass(frozen=True, slots=True)
class ModelPricingEntry:
    """Immutable per-1k-token price schedule in integer micro-USD (1 USD = 1,000,000)."""

    provider: str
    model: str
    input_cost_micro_usd_per_1k: int
    output_cost_micro_usd_per_1k: int
    version: str
    effective_from: datetime


class PricingCatalog:
    """Versioned rate card supporting historical lookup without mutating provider code."""

    def __init__(self, entries: tuple[ModelPricingEntry, ...] = ()) -> None:
        self._entries: dict[tuple[str, str], list[ModelPricingEntry]] = {}
        for entry in entries:
            key = (entry.provider.lower(), entry.model)
            self._entries.setdefault(key, []).append(entry)
        for items in self._entries.values():
            items.sort(key=lambda e: e.effective_from, reverse=True)

    def get_pricing(
        self,
        provider: str,
        model: str,
        *,
        at: datetime | None = None,
    ) -> ModelPricingEntry:
        key = (provider.lower(), model)
        candidates = self._entries.get(key)
        if not candidates:
            raise NotFoundError(
                f"No pricing entry configured for '{provider}/{model}'.",
                code="pricing_not_found",
            )
        target_ts = at or datetime.now(tz=UTC)
        for entry in candidates:
            if entry.effective_from <= target_ts:
                return entry
        raise NotFoundError(
            f"No active pricing version for '{provider}/{model}' at {target_ts.isoformat()}.",
            code="pricing_not_found",
        )


DEFAULT_PRICING_EFFECTIVE = datetime(2026, 1, 1, tzinfo=UTC)

DEFAULT_PRICING_CATALOG = PricingCatalog(
    (
        ModelPricingEntry(
            provider="mock",
            model="mock-gpt-4o-mini",
            input_cost_micro_usd_per_1k=150,
            output_cost_micro_usd_per_1k=600,
            version="2026-01",
            effective_from=DEFAULT_PRICING_EFFECTIVE,
        ),
        ModelPricingEntry(
            provider="mock",
            model="mock-fallback-fast",
            input_cost_micro_usd_per_1k=50,
            output_cost_micro_usd_per_1k=150,
            version="2026-01",
            effective_from=DEFAULT_PRICING_EFFECTIVE,
        ),
        ModelPricingEntry(
            provider="openai",
            model="gpt-4o-mini",
            input_cost_micro_usd_per_1k=150,
            output_cost_micro_usd_per_1k=600,
            version="2026-01",
            effective_from=DEFAULT_PRICING_EFFECTIVE,
        ),
        ModelPricingEntry(
            provider="openai",
            model="gpt-4o",
            input_cost_micro_usd_per_1k=2_500,
            output_cost_micro_usd_per_1k=10_000,
            version="2026-01",
            effective_from=DEFAULT_PRICING_EFFECTIVE,
        ),
        ModelPricingEntry(
            provider="gemini",
            model="gemini-2.0-flash",
            input_cost_micro_usd_per_1k=100,
            output_cost_micro_usd_per_1k=400,
            version="2026-01",
            effective_from=DEFAULT_PRICING_EFFECTIVE,
        ),
        ModelPricingEntry(
            provider="anthropic",
            model="claude-3-5-haiku-latest",
            input_cost_micro_usd_per_1k=800,
            output_cost_micro_usd_per_1k=4_000,
            version="2026-01",
            effective_from=DEFAULT_PRICING_EFFECTIVE,
        ),
        ModelPricingEntry(
            provider="ollama",
            model="llama3.2",
            input_cost_micro_usd_per_1k=0,
            output_cost_micro_usd_per_1k=0,
            version="2026-01",
            effective_from=DEFAULT_PRICING_EFFECTIVE,
        ),
    )
)
