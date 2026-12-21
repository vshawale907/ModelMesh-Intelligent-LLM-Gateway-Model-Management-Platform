"""Real SQL-backed usage analytics endpoints (zero hardcoded analytics)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import cast

from fastapi import APIRouter, Query
from fastapi import Request as FastAPIRequest
from pydantic import BaseModel
from sqlalchemy import Integer, case, func, select

from modelmesh.api.deps import CurrentUserDep, DbSessionDep, OrgServiceDep
from modelmesh.modules.audit.models import Request
from modelmesh.modules.organizations.rbac import OrgRole
from modelmesh.providers.registry import ProviderRegistry

router = APIRouter(prefix="/orgs/{org_id}/usage", tags=["usage"])


class ProviderBreakdownItem(BaseModel):
    provider: str
    requests: int
    tokens: int
    cost_micro_usd: int


class ModelBreakdownItem(BaseModel):
    model: str
    requests: int
    tokens: int
    cost_micro_usd: int


class UsageSummaryResponse(BaseModel):
    total_requests: int
    successful_requests: int
    failed_requests: int
    total_tokens: int
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_micro_usd: int
    avg_latency_ms: float
    fallback_count: int
    fallback_rate_pct: float
    providers_healthy: int
    providers_total: int
    by_provider: list[ProviderBreakdownItem]
    by_model: list[ModelBreakdownItem]


class TimeseriesBucket(BaseModel):
    date: str
    requests: int
    tokens: int
    cost_micro_usd: int
    avg_latency_ms: float


class UsageTimeseriesResponse(BaseModel):
    days: int
    buckets: list[TimeseriesBucket]


@router.get("/summary", response_model=UsageSummaryResponse)
async def get_usage_summary(
    http_request: FastAPIRequest,
    org_id: uuid.UUID,
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
    session: DbSessionDep,
    days: int = Query(default=30, ge=1, le=90),
) -> UsageSummaryResponse:
    await org_service.assert_org_role(
        org_id=org_id,
        user_id=current_user.id,
        minimum_role=OrgRole.VIEWER,
        is_platform_admin=current_user.is_platform_admin,
    )
    since = datetime.now(tz=UTC) - timedelta(days=days)

    agg_stmt = select(
        func.count(Request.id),
        func.coalesce(
            func.sum(case((Request.status == "succeeded", 1), else_=0)),
            0,
        ),
        func.coalesce(
            func.sum(case((Request.status != "succeeded", 1), else_=0)),
            0,
        ),
        func.coalesce(func.sum(Request.prompt_tokens), 0),
        func.coalesce(func.sum(Request.completion_tokens), 0),
        func.coalesce(func.sum(Request.cost_micro_usd), 0),
        func.coalesce(func.avg(Request.latency_ms), 0.0),
        func.coalesce(
            func.sum(case((Request.fallback_used.is_(True), 1), else_=0).cast(Integer)),
            0,
        ),
    ).where(Request.organization_id == org_id, Request.created_at >= since)
    row = (await session.execute(agg_stmt)).one()

    total_requests = int(row[0] or 0)
    successful = int(row[1] or 0)
    failed = int(row[2] or 0)
    prompt_tokens = int(row[3] or 0)
    completion_tokens = int(row[4] or 0)
    total_cost = int(row[5] or 0)
    avg_latency = round(float(row[6] or 0.0), 2)
    fallback_count = int(row[7] or 0)
    fallback_rate = (
        round((fallback_count / total_requests) * 100.0, 2) if total_requests > 0 else 0.0
    )

    provider_stmt = (
        select(
            func.coalesce(Request.final_provider, "unknown"),
            func.count(Request.id),
            func.coalesce(func.sum(Request.prompt_tokens + Request.completion_tokens), 0),
            func.coalesce(func.sum(Request.cost_micro_usd), 0),
        )
        .where(Request.organization_id == org_id, Request.created_at >= since)
        .group_by(func.coalesce(Request.final_provider, "unknown"))
        .order_by(func.count(Request.id).desc())
    )
    by_provider = [
        ProviderBreakdownItem(
            provider=str(p_row[0]),
            requests=int(p_row[1]),
            tokens=int(p_row[2]),
            cost_micro_usd=int(p_row[3]),
        )
        for p_row in (await session.execute(provider_stmt)).all()
    ]

    model_stmt = (
        select(
            func.coalesce(Request.final_model, Request.requested_model),
            func.count(Request.id),
            func.coalesce(func.sum(Request.prompt_tokens + Request.completion_tokens), 0),
            func.coalesce(func.sum(Request.cost_micro_usd), 0),
        )
        .where(Request.organization_id == org_id, Request.created_at >= since)
        .group_by(func.coalesce(Request.final_model, Request.requested_model))
        .order_by(func.count(Request.id).desc())
    )
    by_model = [
        ModelBreakdownItem(
            model=str(m_row[0]),
            requests=int(m_row[1]),
            tokens=int(m_row[2]),
            cost_micro_usd=int(m_row[3]),
        )
        for m_row in (await session.execute(model_stmt)).all()
    ]

    registry = cast(ProviderRegistry, http_request.app.state.provider_registry)
    health_map = await registry.health_check_all()
    providers_total = len(health_map)
    providers_healthy = sum(1 for h in health_map.values() if h.healthy)

    return UsageSummaryResponse(
        total_requests=total_requests,
        successful_requests=successful,
        failed_requests=failed,
        total_tokens=prompt_tokens + completion_tokens,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        estimated_cost_micro_usd=total_cost,
        avg_latency_ms=avg_latency,
        fallback_count=fallback_count,
        fallback_rate_pct=fallback_rate,
        providers_healthy=providers_healthy,
        providers_total=providers_total,
        by_provider=by_provider,
        by_model=by_model,
    )


@router.get("/timeseries", response_model=UsageTimeseriesResponse)
async def get_usage_timeseries(
    org_id: uuid.UUID,
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
    session: DbSessionDep,
    days: int = Query(default=14, ge=1, le=90),
) -> UsageTimeseriesResponse:
    await org_service.assert_org_role(
        org_id=org_id,
        user_id=current_user.id,
        minimum_role=OrgRole.VIEWER,
        is_platform_admin=current_user.is_platform_admin,
    )
    since = datetime.now(tz=UTC) - timedelta(days=days)
    day_bucket = func.date_trunc("day", Request.created_at)

    stmt = (
        select(
            day_bucket.label("bucket"),
            func.count(Request.id),
            func.coalesce(func.sum(Request.prompt_tokens + Request.completion_tokens), 0),
            func.coalesce(func.sum(Request.cost_micro_usd), 0),
            func.coalesce(func.avg(Request.latency_ms), 0.0),
        )
        .where(Request.organization_id == org_id, Request.created_at >= since)
        .group_by(day_bucket)
        .order_by(day_bucket.asc())
    )
    buckets = [
        TimeseriesBucket(
            date=row[0].date().isoformat() if isinstance(row[0], datetime) else str(row[0]),
            requests=int(row[1]),
            tokens=int(row[2]),
            cost_micro_usd=int(row[3]),
            avg_latency_ms=round(float(row[4] or 0.0), 2),
        )
        for row in (await session.execute(stmt)).all()
    ]
    return UsageTimeseriesResponse(days=days, buckets=buckets)
