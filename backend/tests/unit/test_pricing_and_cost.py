"""Unit tests for versioned model pricing and exact Decimal cost calculation."""

from __future__ import annotations

import pathlib
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from modelmesh.core.exceptions import NotFoundError
from modelmesh.modules.usage.calculator import (
    calculate_cost,
    estimate_max_request_cost_micro_usd,
    estimate_prompt_tokens,
)
from modelmesh.modules.usage.pricing import (
    DEFAULT_PRICING_CATALOG,
    ModelPricingEntry,
    PricingCatalog,
)


def test_versioned_pricing_lookup_selects_effective_version() -> None:
    catalog = PricingCatalog(
        (
            ModelPricingEntry(
                provider="openai",
                model="gpt-4o",
                input_cost_micro_usd_per_1k=5_000,
                output_cost_micro_usd_per_1k=15_000,
                version="v1",
                effective_from=datetime(2025, 1, 1, tzinfo=UTC),
            ),
            ModelPricingEntry(
                provider="openai",
                model="gpt-4o",
                input_cost_micro_usd_per_1k=2_500,
                output_cost_micro_usd_per_1k=10_000,
                version="v2",
                effective_from=datetime(2026, 1, 1, tzinfo=UTC),
            ),
        )
    )

    assert (
        catalog.get_pricing("openai", "gpt-4o", at=datetime(2025, 6, 1, tzinfo=UTC)).version == "v1"
    )
    assert (
        catalog.get_pricing("openai", "gpt-4o", at=datetime(2026, 6, 1, tzinfo=UTC)).version == "v2"
    )

    with pytest.raises(NotFoundError):
        catalog.get_pricing("openai", "unknown-model")


def test_decimal_cost_precision_and_estimated_vs_actual_distinction() -> None:
    pricing = DEFAULT_PRICING_CATALOG.get_pricing("openai", "gpt-4o-mini")
    # 333 input tokens @ 150/1k = 49.95 -> 50; 777 output tokens @ 600/1k = 466.2 -> 466
    breakdown = calculate_cost(
        pricing=pricing,
        input_tokens=333,
        output_tokens=777,
    )
    assert breakdown.input_cost_micro_usd == 50
    assert breakdown.output_cost_micro_usd == 466
    assert breakdown.estimated_cost_micro_usd == 516
    assert breakdown.estimated_cost_usd == Decimal("0.000516")
    assert breakdown.actual_billed_micro_usd is None
    assert breakdown.pricing_version == "2026-01"

    reconciled = calculate_cost(
        pricing=pricing,
        input_tokens=333,
        output_tokens=777,
        actual_billed_micro_usd=520,
    )
    assert reconciled.estimated_cost_micro_usd == 516
    assert reconciled.actual_billed_micro_usd == 520

    est_tokens = estimate_prompt_tokens(["Hello world!" * 10])
    assert est_tokens > 0
    max_cost = estimate_max_request_cost_micro_usd(
        pricing=pricing,
        estimated_input_tokens=est_tokens,
        max_output_tokens=100,
    )
    assert max_cost >= 60


def test_no_hardcoded_pricing_inside_provider_adapters() -> None:
    providers_dir = pathlib.Path(__file__).resolve().parents[2] / "src" / "modelmesh" / "providers"
    for py_file in providers_dir.glob("*.py"):
        content = py_file.read_text(encoding="utf-8").lower()
        assert "cost_micro_usd" not in content, f"Hardcoded pricing found in {py_file.name}"
        assert "price_per" not in content, f"Hardcoded pricing found in {py_file.name}"
