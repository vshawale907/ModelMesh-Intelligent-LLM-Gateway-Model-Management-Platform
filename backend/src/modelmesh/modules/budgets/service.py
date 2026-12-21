"""Safe atomic two-phase budget reservation, reconciliation, and reaper service."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol

from sqlalchemy import ColumnElement, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from modelmesh.core.exceptions import BudgetExceededError
from modelmesh.modules.budgets.models import Budget, BudgetReservation


@dataclass(frozen=True, slots=True)
class ReservationHandle:
    """Returned after Phase A succeeds; passed to Phase B (settle) or Phase C (release)."""

    request_id: str
    estimated_micro_usd: int
    budget_ids: tuple[uuid.UUID, ...]
    alert_triggered_budget_ids: tuple[uuid.UUID, ...] = ()


@dataclass(frozen=True, slots=True)
class BudgetSnapshot:
    """Read-only view of a budget balance for assertions and reporting."""

    budget_id: uuid.UUID
    organization_id: uuid.UUID
    user_id: uuid.UUID | None
    period: str
    limit_micro_usd: int
    spent_micro_usd: int
    reserved_micro_usd: int
    hard_limit: bool
    alert_threshold_pct: int

    @property
    def available_micro_usd(self) -> int:
        return max(0, self.limit_micro_usd - self.spent_micro_usd - self.reserved_micro_usd)


class BudgetStoreProtocol(Protocol):
    async def reserve(
        self,
        *,
        organization_id: uuid.UUID,
        user_id: uuid.UUID | None,
        request_id: str,
        estimated_micro_usd: int,
        now: datetime,
        ttl_seconds: int,
    ) -> ReservationHandle: ...

    async def settle(
        self,
        *,
        handle: ReservationHandle,
        actual_micro_usd: int,
    ) -> None: ...

    async def release(self, *, handle: ReservationHandle) -> None: ...

    async def reap_expired(self, *, now: datetime) -> int: ...


def _is_alert_triggered(
    *,
    spent: int,
    reserved: int,
    limit: int,
    threshold_pct: int,
) -> bool:
    if limit <= 0:
        return (spent + reserved) > 0
    return (spent + reserved) * 100 >= limit * threshold_pct


class SqlAlchemyBudgetStore:
    """PostgreSQL-backed budget store using deterministic row-level FOR UPDATE locking.

    Locks org budgets before user budgets, ordered by UUID, preventing deadlocks while
    guaranteeing zero concurrent overspend on hard limits.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _lock_active_budgets(
        self,
        *,
        organization_id: uuid.UUID,
        user_id: uuid.UUID | None,
        now: datetime,
    ) -> list[Budget]:
        scope_filter: ColumnElement[bool]
        if user_id is None:
            scope_filter = Budget.user_id.is_(None)
        else:
            scope_filter = or_(Budget.user_id.is_(None), Budget.user_id == user_id)

        stmt = (
            select(Budget)
            .where(
                Budget.organization_id == organization_id,
                scope_filter,
                Budget.period_start <= now,
                Budget.period_end > now,
            )
            .order_by(Budget.user_id.is_(None).desc(), Budget.period.asc(), Budget.id.asc())
            .with_for_update()
        )
        return list((await self._session.scalars(stmt)).all())

    async def reserve(
        self,
        *,
        organization_id: uuid.UUID,
        user_id: uuid.UUID | None,
        request_id: str,
        estimated_micro_usd: int,
        now: datetime,
        ttl_seconds: int,
    ) -> ReservationHandle:
        budgets = await self._lock_active_budgets(
            organization_id=organization_id,
            user_id=user_id,
            now=now,
        )

        # Validate ALL hard budgets before mutating any row (all-or-nothing atomicity).
        for budget in budgets:
            if (
                budget.hard_limit
                and (budget.spent_micro_usd + budget.reserved_micro_usd + estimated_micro_usd)
                > budget.limit_micro_usd
            ):
                scope = "user" if budget.user_id is not None else "organization"
                raise BudgetExceededError(
                    f"Insufficient {scope} {budget.period} budget for this request.",
                    code="budget_exceeded",
                    details={
                        "scope": scope,
                        "period": budget.period,
                        "limit_micro_usd": budget.limit_micro_usd,
                        "remaining_micro_usd": max(
                            0,
                            budget.limit_micro_usd
                            - budget.spent_micro_usd
                            - budget.reserved_micro_usd,
                        ),
                    },
                )

        expires_at = now + timedelta(seconds=ttl_seconds)
        alert_ids: list[uuid.UUID] = []
        for budget in budgets:
            budget.reserved_micro_usd += estimated_micro_usd
            if _is_alert_triggered(
                spent=budget.spent_micro_usd,
                reserved=budget.reserved_micro_usd,
                limit=budget.limit_micro_usd,
                threshold_pct=budget.alert_threshold_pct,
            ):
                alert_ids.append(budget.id)
            self._session.add(
                BudgetReservation(
                    budget_id=budget.id,
                    request_id=request_id,
                    reserved_micro_usd=estimated_micro_usd,
                    status="reserved",
                    expires_at=expires_at,
                )
            )
        await self._session.flush()
        return ReservationHandle(
            request_id=request_id,
            estimated_micro_usd=estimated_micro_usd,
            budget_ids=tuple(b.id for b in budgets),
            alert_triggered_budget_ids=tuple(alert_ids),
        )

    async def settle(self, *, handle: ReservationHandle, actual_micro_usd: int) -> None:
        if not handle.budget_ids:
            return
        reservations = list(
            (
                await self._session.scalars(
                    select(BudgetReservation)
                    .where(
                        BudgetReservation.request_id == handle.request_id,
                        BudgetReservation.status == "reserved",
                    )
                    .with_for_update()
                )
            ).all()
        )
        for res in reservations:
            budget = await self._session.get(Budget, res.budget_id, with_for_update=True)
            if budget is not None:
                budget.reserved_micro_usd = max(
                    0, budget.reserved_micro_usd - res.reserved_micro_usd
                )
                budget.spent_micro_usd += actual_micro_usd
            res.actual_micro_usd = actual_micro_usd
            res.status = "settled"
        await self._session.flush()

    async def release(self, *, handle: ReservationHandle) -> None:
        if not handle.budget_ids:
            return
        reservations = list(
            (
                await self._session.scalars(
                    select(BudgetReservation)
                    .where(
                        BudgetReservation.request_id == handle.request_id,
                        BudgetReservation.status == "reserved",
                    )
                    .with_for_update()
                )
            ).all()
        )
        for res in reservations:
            budget = await self._session.get(Budget, res.budget_id, with_for_update=True)
            if budget is not None:
                budget.reserved_micro_usd = max(
                    0, budget.reserved_micro_usd - res.reserved_micro_usd
                )
            res.actual_micro_usd = 0
            res.status = "released"
        await self._session.flush()

    async def reap_expired(self, *, now: datetime) -> int:
        expired = list(
            (
                await self._session.scalars(
                    select(BudgetReservation)
                    .where(
                        BudgetReservation.status == "reserved",
                        BudgetReservation.expires_at <= now,
                    )
                    .with_for_update()
                )
            ).all()
        )
        for res in expired:
            budget = await self._session.get(Budget, res.budget_id, with_for_update=True)
            if budget is not None:
                budget.reserved_micro_usd = max(
                    0, budget.reserved_micro_usd - res.reserved_micro_usd
                )
            res.actual_micro_usd = 0
            res.status = "expired"
        await self._session.flush()
        return len(expired)


@dataclass
class _MemBudget:
    id: uuid.UUID
    organization_id: uuid.UUID
    user_id: uuid.UUID | None
    period: str
    limit_micro_usd: int
    period_start: datetime
    period_end: datetime
    spent_micro_usd: int = 0
    reserved_micro_usd: int = 0
    hard_limit: bool = True
    alert_threshold_pct: int = 80


@dataclass
class _MemReservation:
    budget_id: uuid.UUID
    request_id: str
    reserved_micro_usd: int
    expires_at: datetime
    status: str = "reserved"
    actual_micro_usd: int | None = None


class InMemoryBudgetStore:
    """Asyncio-locked atomic budget store for unit and concurrency stress tests."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._budgets: dict[uuid.UUID, _MemBudget] = {}
        self._reservations: list[_MemReservation] = []

    def add_budget(
        self,
        *,
        organization_id: uuid.UUID,
        user_id: uuid.UUID | None = None,
        period: str = "monthly",
        limit_micro_usd: int,
        period_start: datetime | None = None,
        period_end: datetime | None = None,
        hard_limit: bool = True,
        alert_threshold_pct: int = 80,
    ) -> uuid.UUID:
        now = datetime.now(tz=UTC)
        budget = _MemBudget(
            id=uuid.uuid4(),
            organization_id=organization_id,
            user_id=user_id,
            period=period,
            limit_micro_usd=limit_micro_usd,
            period_start=period_start or (now - timedelta(hours=1)),
            period_end=period_end or (now + timedelta(days=30)),
            hard_limit=hard_limit,
            alert_threshold_pct=alert_threshold_pct,
        )
        self._budgets[budget.id] = budget
        return budget.id

    def snapshot(self, budget_id: uuid.UUID) -> BudgetSnapshot:
        b = self._budgets[budget_id]
        return BudgetSnapshot(
            budget_id=b.id,
            organization_id=b.organization_id,
            user_id=b.user_id,
            period=b.period,
            limit_micro_usd=b.limit_micro_usd,
            spent_micro_usd=b.spent_micro_usd,
            reserved_micro_usd=b.reserved_micro_usd,
            hard_limit=b.hard_limit,
            alert_threshold_pct=b.alert_threshold_pct,
        )

    async def reserve(
        self,
        *,
        organization_id: uuid.UUID,
        user_id: uuid.UUID | None,
        request_id: str,
        estimated_micro_usd: int,
        now: datetime,
        ttl_seconds: int,
    ) -> ReservationHandle:
        async with self._lock:
            applicable = [
                b
                for b in self._budgets.values()
                if b.organization_id == organization_id
                and (b.user_id is None or (user_id is not None and b.user_id == user_id))
                and b.period_start <= now < b.period_end
            ]
            applicable.sort(key=lambda b: (b.user_id is not None, b.period, str(b.id)))

            for b in applicable:
                if (
                    b.hard_limit
                    and (b.spent_micro_usd + b.reserved_micro_usd + estimated_micro_usd)
                    > b.limit_micro_usd
                ):
                    scope = "user" if b.user_id is not None else "organization"
                    raise BudgetExceededError(
                        f"Insufficient {scope} {b.period} budget for this request.",
                        code="budget_exceeded",
                        details={
                            "scope": scope,
                            "period": b.period,
                            "limit_micro_usd": b.limit_micro_usd,
                            "remaining_micro_usd": max(
                                0, b.limit_micro_usd - b.spent_micro_usd - b.reserved_micro_usd
                            ),
                        },
                    )

            expires_at = now + timedelta(seconds=ttl_seconds)
            alert_ids: list[uuid.UUID] = []
            for b in applicable:
                b.reserved_micro_usd += estimated_micro_usd
                if _is_alert_triggered(
                    spent=b.spent_micro_usd,
                    reserved=b.reserved_micro_usd,
                    limit=b.limit_micro_usd,
                    threshold_pct=b.alert_threshold_pct,
                ):
                    alert_ids.append(b.id)
                self._reservations.append(
                    _MemReservation(
                        budget_id=b.id,
                        request_id=request_id,
                        reserved_micro_usd=estimated_micro_usd,
                        expires_at=expires_at,
                    )
                )
            return ReservationHandle(
                request_id=request_id,
                estimated_micro_usd=estimated_micro_usd,
                budget_ids=tuple(b.id for b in applicable),
                alert_triggered_budget_ids=tuple(alert_ids),
            )

    async def settle(self, *, handle: ReservationHandle, actual_micro_usd: int) -> None:
        async with self._lock:
            for res in self._reservations:
                if res.request_id == handle.request_id and res.status == "reserved":
                    budget = self._budgets[res.budget_id]
                    budget.reserved_micro_usd = max(
                        0, budget.reserved_micro_usd - res.reserved_micro_usd
                    )
                    budget.spent_micro_usd += actual_micro_usd
                    res.actual_micro_usd = actual_micro_usd
                    res.status = "settled"

    async def release(self, *, handle: ReservationHandle) -> None:
        async with self._lock:
            for res in self._reservations:
                if res.request_id == handle.request_id and res.status == "reserved":
                    budget = self._budgets[res.budget_id]
                    budget.reserved_micro_usd = max(
                        0, budget.reserved_micro_usd - res.reserved_micro_usd
                    )
                    res.actual_micro_usd = 0
                    res.status = "released"

    async def reap_expired(self, *, now: datetime) -> int:
        async with self._lock:
            count = 0
            for res in self._reservations:
                if res.status == "reserved" and res.expires_at <= now:
                    budget = self._budgets[res.budget_id]
                    budget.reserved_micro_usd = max(
                        0, budget.reserved_micro_usd - res.reserved_micro_usd
                    )
                    res.actual_micro_usd = 0
                    res.status = "expired"
                    count += 1
            return count


class BudgetService:
    """Enforces per-request caps plus atomic two-phase org/user daily/monthly budgets."""

    def __init__(
        self,
        store: BudgetStoreProtocol,
        *,
        reservation_ttl_seconds: int = 120,
    ) -> None:
        self._store = store
        self._ttl_seconds = reservation_ttl_seconds

    async def reserve_for_request(
        self,
        *,
        organization_id: uuid.UUID,
        user_id: uuid.UUID | None,
        request_id: str,
        estimated_micro_usd: int,
        per_request_limit_micro_usd: int | None = None,
        now: datetime | None = None,
    ) -> ReservationHandle:
        if estimated_micro_usd < 0:
            raise ValueError("estimated_micro_usd must be non-negative.")

        if (
            per_request_limit_micro_usd is not None
            and estimated_micro_usd > per_request_limit_micro_usd
        ):
            raise BudgetExceededError(
                "Estimated request cost exceeds the per-request budget limit.",
                code="per_request_budget_exceeded",
                details={
                    "estimated_micro_usd": estimated_micro_usd,
                    "per_request_limit_micro_usd": per_request_limit_micro_usd,
                },
            )

        return await self._store.reserve(
            organization_id=organization_id,
            user_id=user_id,
            request_id=request_id,
            estimated_micro_usd=estimated_micro_usd,
            now=now or datetime.now(tz=UTC),
            ttl_seconds=self._ttl_seconds,
        )

    async def settle(self, *, handle: ReservationHandle, actual_micro_usd: int) -> None:
        if actual_micro_usd < 0:
            raise ValueError("actual_micro_usd must be non-negative.")
        await self._store.settle(handle=handle, actual_micro_usd=actual_micro_usd)

    async def release(self, *, handle: ReservationHandle) -> None:
        await self._store.release(handle=handle)

    async def reap_expired(self, *, now: datetime | None = None) -> int:
        return await self._store.reap_expired(now=now or datetime.now(tz=UTC))
