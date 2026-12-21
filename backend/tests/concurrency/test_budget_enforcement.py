"""Concurrency, lifecycle, reconciliation, and token accounting tests for budgets & usage."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from modelmesh.core.exceptions import BudgetExceededError
from modelmesh.modules.budgets.service import BudgetService, InMemoryBudgetStore
from modelmesh.modules.usage.tracking import InMemoryUsageSink, UsageTracker


async def test_concurrent_budget_reservations_prevent_overspend() -> None:
    org_id = uuid.uuid4()
    user_id = uuid.uuid4()
    store = InMemoryBudgetStore()
    org_budget_id = store.add_budget(
        organization_id=org_id,
        user_id=None,
        period="monthly",
        limit_micro_usd=1_000_000,  # $1.00
    )
    user_budget_id = store.add_budget(
        organization_id=org_id,
        user_id=user_id,
        period="daily",
        limit_micro_usd=2_000_000,  # $2.00 (higher than org limit)
    )
    service = BudgetService(store)

    async def _try_reserve(i: int) -> bool:
        try:
            await service.reserve_for_request(
                organization_id=org_id,
                user_id=user_id,
                request_id=f"req_storm_{i}",
                estimated_micro_usd=100_000,  # $0.10 each
            )
            return True
        except BudgetExceededError:
            return False

    results = await asyncio.gather(*(_try_reserve(i) for i in range(40)))
    assert sum(results) == 10
    assert results.count(False) == 30
    # Org budget is exactly exhausted; user budget holds ONLY the 10 succeeded reservations!
    assert store.snapshot(org_budget_id).reserved_micro_usd == 1_000_000
    assert store.snapshot(user_budget_id).reserved_micro_usd == 1_000_000
    assert store.snapshot(org_budget_id).available_micro_usd == 0


async def test_per_request_limit_settlement_release_and_reaper() -> None:
    org_id = uuid.uuid4()
    user_id = uuid.uuid4()
    now = datetime.now(tz=UTC)
    store = InMemoryBudgetStore()
    budget_id = store.add_budget(
        organization_id=org_id,
        user_id=user_id,
        period="daily",
        limit_micro_usd=100_000,
        alert_threshold_pct=80,
    )
    service = BudgetService(store, reservation_ttl_seconds=60)

    # Per-request cap blocks oversized billable call
    with pytest.raises(BudgetExceededError) as cap_exc:
        await service.reserve_for_request(
            organization_id=org_id,
            user_id=user_id,
            request_id="req_big",
            estimated_micro_usd=50_000,
            per_request_limit_micro_usd=25_000,
            now=now,
        )
    assert cap_exc.value.code == "per_request_budget_exceeded"
    assert store.snapshot(budget_id).reserved_micro_usd == 0

    # Reserve 85k (triggers 80% alert), then settle actual 30k (55k released!)
    h1 = await service.reserve_for_request(
        organization_id=org_id,
        user_id=user_id,
        request_id="req_ok",
        estimated_micro_usd=85_000,
        now=now,
    )
    assert budget_id in h1.alert_triggered_budget_ids
    await service.settle(handle=h1, actual_micro_usd=30_000)
    assert store.snapshot(budget_id).spent_micro_usd == 30_000
    assert store.snapshot(budget_id).reserved_micro_usd == 0

    # Failed provider call releases full reservation (0 charge!)
    h2 = await service.reserve_for_request(
        organization_id=org_id,
        user_id=user_id,
        request_id="req_fail",
        estimated_micro_usd=40_000,
        now=now,
    )
    await service.release(handle=h2)
    assert store.snapshot(budget_id).spent_micro_usd == 30_000
    assert store.snapshot(budget_id).reserved_micro_usd == 0

    # Stale crashed-worker reservation is reaped cleanly after TTL
    await service.reserve_for_request(
        organization_id=org_id,
        user_id=user_id,
        request_id="req_stale",
        estimated_micro_usd=20_000,
        now=now,
    )
    assert await service.reap_expired(now=now + timedelta(seconds=30)) == 0
    assert await service.reap_expired(now=now + timedelta(seconds=61)) == 1
    assert store.snapshot(budget_id).reserved_micro_usd == 0


async def test_usage_tracker_records_billable_and_non_billable_attempts() -> None:
    sink = InMemoryUsageSink()
    tracker = UsageTracker(sink)
    org_id = uuid.uuid4()
    user_id = uuid.uuid4()
    key_id = uuid.uuid4()

    failed = await tracker.record_failed_attempt(
        request_id="req_100",
        provider_attempt_id="att_1",
        organization_id=org_id,
        user_id=user_id,
        api_key_id=key_id,
        provider="openai",
        model="gpt-4o-mini",
        pricing_version="2026-01",
        request_duration_ms=420,
    )
    succeeded = await tracker.record_success(
        request_id="req_100",
        provider_attempt_id="att_2",
        organization_id=org_id,
        user_id=user_id,
        api_key_id=key_id,
        provider="gemini",
        model="gemini-2.0-flash",
        input_tokens=100,
        output_tokens=50,
        estimated_cost_micro_usd=30,
        pricing_version="2026-01",
        request_duration_ms=180,
    )

    assert failed.billable is False
    assert failed.estimated_cost_micro_usd == 0
    assert succeeded.billable is True
    assert succeeded.total_tokens == 150
    assert succeeded.provider_attempt_id == "att_2"
    assert succeeded.actual_billed_micro_usd is None
    assert len(sink.events) == 2
