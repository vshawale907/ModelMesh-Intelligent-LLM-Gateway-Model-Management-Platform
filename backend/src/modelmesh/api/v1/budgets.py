"""Organization-scoped budget management routes."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from modelmesh.api.deps import (
    AuditServiceDep,
    ClientIpDep,
    CurrentUserDep,
    DbSessionDep,
    OrgServiceDep,
)
from modelmesh.core.exceptions import NotFoundError
from modelmesh.modules.budgets.models import Budget
from modelmesh.modules.organizations.rbac import OrgRole

router = APIRouter(prefix="/orgs/{org_id}/budgets", tags=["budgets"])


class BudgetCreateRequest(BaseModel):
    period: Literal["daily", "monthly"]
    limit_micro_usd: int = Field(ge=0)
    user_id: uuid.UUID | None = None
    hard_limit: bool = True
    alert_threshold_pct: int = Field(default=80, ge=0, le=100)


class BudgetUpdateRequest(BaseModel):
    limit_micro_usd: int | None = Field(default=None, ge=0)
    hard_limit: bool | None = None
    alert_threshold_pct: int | None = Field(default=None, ge=0, le=100)


class BudgetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    user_id: uuid.UUID | None
    period: str
    limit_micro_usd: int
    spent_micro_usd: int
    reserved_micro_usd: int
    period_start: datetime
    period_end: datetime
    hard_limit: bool
    alert_threshold_pct: int
    updated_at: datetime


@router.get("", response_model=list[BudgetOut])
async def list_budgets(
    org_id: uuid.UUID,
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
    session: DbSessionDep,
) -> list[BudgetOut]:
    await org_service.assert_org_role(
        org_id=org_id,
        user_id=current_user.id,
        minimum_role=OrgRole.VIEWER,
        is_platform_admin=current_user.is_platform_admin,
    )
    stmt = (
        select(Budget)
        .where(Budget.organization_id == org_id)
        .order_by(Budget.user_id.is_(None).desc(), Budget.period.asc(), Budget.created_at.desc())
    )
    rows = list((await session.scalars(stmt)).all())
    return [BudgetOut.model_validate(row) for row in rows]


@router.post("", response_model=BudgetOut, status_code=status.HTTP_201_CREATED)
async def create_budget(
    org_id: uuid.UUID,
    payload: BudgetCreateRequest,
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
    audit_service: AuditServiceDep,
    session: DbSessionDep,
    client_ip: ClientIpDep,
) -> BudgetOut:
    await org_service.assert_org_role(
        org_id=org_id,
        user_id=current_user.id,
        minimum_role=OrgRole.ADMIN,
        is_platform_admin=current_user.is_platform_admin,
    )
    now = datetime.now(tz=UTC)
    if payload.period == "daily":
        period_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        period_end = period_start + timedelta(days=1)
    else:
        period_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        next_month = (period_start + timedelta(days=32)).replace(day=1)
        period_end = next_month

    budget = Budget(
        organization_id=org_id,
        user_id=payload.user_id,
        period=payload.period,
        limit_micro_usd=payload.limit_micro_usd,
        spent_micro_usd=0,
        reserved_micro_usd=0,
        period_start=period_start,
        period_end=period_end,
        hard_limit=payload.hard_limit,
        alert_threshold_pct=payload.alert_threshold_pct,
    )
    session.add(budget)
    await session.flush()
    await audit_service.record(
        organization_id=org_id,
        actor_user_id=current_user.id,
        action="budget.created",
        resource_type="budget",
        resource_id=str(budget.id),
        ip_address=client_ip,
        diff={"period": budget.period, "limit_micro_usd": budget.limit_micro_usd},
    )
    await session.commit()
    return BudgetOut.model_validate(budget)


@router.patch("/{budget_id}", response_model=BudgetOut)
async def update_budget(
    org_id: uuid.UUID,
    budget_id: uuid.UUID,
    payload: BudgetUpdateRequest,
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
    audit_service: AuditServiceDep,
    session: DbSessionDep,
    client_ip: ClientIpDep,
) -> BudgetOut:
    await org_service.assert_org_role(
        org_id=org_id,
        user_id=current_user.id,
        minimum_role=OrgRole.ADMIN,
        is_platform_admin=current_user.is_platform_admin,
    )
    stmt = select(Budget).where(Budget.id == budget_id, Budget.organization_id == org_id)
    budget = (await session.scalars(stmt)).first()
    if budget is None:
        raise NotFoundError("Budget not found.")

    if payload.limit_micro_usd is not None:
        budget.limit_micro_usd = payload.limit_micro_usd
    if payload.hard_limit is not None:
        budget.hard_limit = payload.hard_limit
    if payload.alert_threshold_pct is not None:
        budget.alert_threshold_pct = payload.alert_threshold_pct

    await audit_service.record(
        organization_id=org_id,
        actor_user_id=current_user.id,
        action="budget.updated",
        resource_type="budget",
        resource_id=str(budget.id),
        ip_address=client_ip,
        diff={"limit_micro_usd": budget.limit_micro_usd, "hard_limit": budget.hard_limit},
    )
    await session.commit()
    return BudgetOut.model_validate(budget)
