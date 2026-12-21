"""Organization-scoped request history and provider-attempt inspection routes."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select

from modelmesh.api.deps import CurrentUserDep, DbSessionDep, OrgServiceDep
from modelmesh.core.exceptions import NotFoundError
from modelmesh.modules.audit.models import Request, RequestAttempt
from modelmesh.modules.organizations.rbac import OrgRole

router = APIRouter(prefix="/orgs/{org_id}/logs", tags=["logs"])


class RequestAttemptOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    attempt_number: int
    provider_slug: str
    model_key: str
    outcome: str
    http_status: int | None
    latency_ms: int
    error_class: str | None
    error_message_safe: str | None
    is_retry: bool
    is_fallback: bool
    created_at: datetime


class GatewayRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    request_id: str
    organization_id: uuid.UUID
    user_id: uuid.UUID | None
    api_key_id: uuid.UUID
    requested_model: str
    final_provider: str | None
    final_model: str | None
    status: str
    http_status: int
    fallback_used: bool
    attempt_count: int
    latency_ms: int
    prompt_tokens: int
    completion_tokens: int
    cost_micro_usd: int
    error_code: str | None
    metadata_redacted: dict[str, Any]
    created_at: datetime


class GatewayRequestDetailOut(GatewayRequestOut):
    attempts: list[RequestAttemptOut]


class GatewayRequestListOut(BaseModel):
    items: list[GatewayRequestOut]
    total: int
    limit: int
    offset: int


@router.get("/requests", response_model=GatewayRequestListOut)
async def list_requests(
    org_id: uuid.UUID,
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
    session: DbSessionDep,
    status_filter: str | None = Query(default=None, alias="status"),
    fallback_only: bool = Query(default=False),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> GatewayRequestListOut:
    await org_service.assert_org_role(
        org_id=org_id,
        user_id=current_user.id,
        minimum_role=OrgRole.VIEWER,
        is_platform_admin=current_user.is_platform_admin,
    )
    filters = [Request.organization_id == org_id]
    if status_filter in {"succeeded", "failed", "rejected"}:
        filters.append(Request.status == status_filter)
    if fallback_only:
        filters.append(Request.fallback_used.is_(True))

    total = int(
        await session.scalar(select(func.count()).select_from(Request).where(*filters)) or 0
    )
    stmt = (
        select(Request)
        .where(*filters)
        .order_by(Request.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    items = list((await session.scalars(stmt)).all())
    return GatewayRequestListOut(
        items=[GatewayRequestOut.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/requests/{request_id}", response_model=GatewayRequestDetailOut)
async def get_request_detail(
    org_id: uuid.UUID,
    request_id: str,
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
    session: DbSessionDep,
) -> GatewayRequestDetailOut:
    await org_service.assert_org_role(
        org_id=org_id,
        user_id=current_user.id,
        minimum_role=OrgRole.VIEWER,
        is_platform_admin=current_user.is_platform_admin,
    )
    stmt = select(Request).where(
        Request.organization_id == org_id,
        Request.request_id == request_id,
    )
    req = (await session.scalars(stmt)).first()
    if req is None:
        raise NotFoundError("Gateway request not found.")

    attempts_stmt = (
        select(RequestAttempt)
        .where(RequestAttempt.gateway_request_id == req.id)
        .order_by(RequestAttempt.attempt_number.asc())
    )
    attempts = list((await session.scalars(attempts_stmt)).all())
    base = GatewayRequestOut.model_validate(req)
    return GatewayRequestDetailOut(
        **base.model_dump(),
        attempts=[RequestAttemptOut.model_validate(a) for a in attempts],
    )
