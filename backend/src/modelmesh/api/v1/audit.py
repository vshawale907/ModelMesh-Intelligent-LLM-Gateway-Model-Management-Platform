"""Thin HTTP route for organization-scoped management audit logs."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Query

from modelmesh.api.deps import AuditServiceDep, CurrentUserDep, OrgServiceDep
from modelmesh.modules.audit.schemas import AuditLogListResponse, AuditLogResponse
from modelmesh.modules.organizations.rbac import OrgRole

router = APIRouter(prefix="/orgs/{org_id}/audit-logs", tags=["audit"])


@router.get("", response_model=AuditLogListResponse)
async def list_audit_logs(
    org_id: uuid.UUID,
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
    audit_service: AuditServiceDep,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> AuditLogListResponse:
    """List redacted management audit trail for an organization (admin+)."""
    await org_service.assert_org_role(
        org_id=org_id,
        user_id=current_user.id,
        minimum_role=OrgRole.ADMIN,
        is_platform_admin=current_user.is_platform_admin,
    )
    items, total = await audit_service.list_for_org(org_id, limit=limit, offset=offset)
    return AuditLogListResponse(
        items=[AuditLogResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )
