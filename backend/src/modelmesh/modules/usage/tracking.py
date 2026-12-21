"""Usage event tracking capturing tokens, provider, model, attempt ID, cost, and latency."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol


@dataclass(frozen=True, slots=True)
class UsageEvent:
    """Immutable billable or non-billable usage accounting record."""

    request_id: str
    provider_attempt_id: str | None
    organization_id: uuid.UUID
    user_id: uuid.UUID | None
    api_key_id: uuid.UUID
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    total_tokens: int
    estimated_cost_micro_usd: int
    actual_billed_micro_usd: int | None
    pricing_version: str
    request_duration_ms: int
    timestamp: datetime
    billable: bool = True


class UsageSinkProtocol(Protocol):
    async def append(self, event: UsageEvent) -> None: ...


class InMemoryUsageSink:
    """Thread/async-friendly in-memory sink used for unit and accounting tests."""

    def __init__(self) -> None:
        self.events: list[UsageEvent] = []

    async def append(self, event: UsageEvent) -> None:
        self.events.append(event)


class UsageTracker:
    """Records normalized usage events while keeping failed attempts non-billable."""

    def __init__(self, sink: UsageSinkProtocol) -> None:
        self._sink = sink

    async def record_success(
        self,
        *,
        request_id: str,
        provider_attempt_id: str | None,
        organization_id: uuid.UUID,
        user_id: uuid.UUID | None,
        api_key_id: uuid.UUID,
        provider: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        estimated_cost_micro_usd: int,
        actual_billed_micro_usd: int | None = None,
        pricing_version: str,
        request_duration_ms: int,
        timestamp: datetime | None = None,
    ) -> UsageEvent:
        event = UsageEvent(
            request_id=request_id,
            provider_attempt_id=provider_attempt_id,
            organization_id=organization_id,
            user_id=user_id,
            api_key_id=api_key_id,
            provider=provider,
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=input_tokens + output_tokens,
            estimated_cost_micro_usd=estimated_cost_micro_usd,
            actual_billed_micro_usd=actual_billed_micro_usd,
            pricing_version=pricing_version,
            request_duration_ms=max(0, request_duration_ms),
            timestamp=timestamp or datetime.now(tz=UTC),
            billable=True,
        )
        await self._sink.append(event)
        return event

    async def record_failed_attempt(
        self,
        *,
        request_id: str,
        provider_attempt_id: str | None,
        organization_id: uuid.UUID,
        user_id: uuid.UUID | None,
        api_key_id: uuid.UUID,
        provider: str,
        model: str,
        pricing_version: str,
        request_duration_ms: int,
        timestamp: datetime | None = None,
    ) -> UsageEvent:
        """Record a non-billable zero-cost event for a failed provider attempt."""
        event = UsageEvent(
            request_id=request_id,
            provider_attempt_id=provider_attempt_id,
            organization_id=organization_id,
            user_id=user_id,
            api_key_id=api_key_id,
            provider=provider,
            model=model,
            input_tokens=0,
            output_tokens=0,
            total_tokens=0,
            estimated_cost_micro_usd=0,
            actual_billed_micro_usd=None,
            pricing_version=pricing_version,
            request_duration_ms=max(0, request_duration_ms),
            timestamp=timestamp or datetime.now(tz=UTC),
            billable=False,
        )
        await self._sink.append(event)
        return event
