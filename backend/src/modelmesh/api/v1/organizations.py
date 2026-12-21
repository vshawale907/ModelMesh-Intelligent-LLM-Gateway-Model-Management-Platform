"""Thin HTTP routes for organization management and RBAC memberships."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Response, status

from modelmesh.api.deps import ClientIpDep, CurrentUserDep, DbSessionDep, OrgServiceDep
from modelmesh.modules.organizations.rbac import OrgRole
from modelmesh.modules.organizations.schemas import (
    MemberAddRequest,
    MemberRoleUpdateRequest,
    OrganizationCreateRequest,
    OrganizationResponse,
    OrganizationUpdateRequest,
    OrgMemberResponse,
)

router = APIRouter(prefix="/orgs", tags=["organizations"])


@router.post("", response_model=OrganizationResponse, status_code=status.HTTP_201_CREATED)
async def create_org(
    payload: OrganizationCreateRequest,
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
    session: DbSessionDep,
    client_ip: ClientIpDep,
) -> OrganizationResponse:
    """Create a new organization; caller becomes owner."""
    org = await org_service.create_org(
        payload,
        creator_user_id=current_user.id,
        ip_address=client_ip,
    )
    await session.commit()
    return OrganizationResponse.model_validate(org)


@router.get("", response_model=list[OrganizationResponse])
async def list_orgs(
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
) -> list[OrganizationResponse]:
    """List organizations the caller belongs to."""
    orgs = await org_service.list_user_orgs(current_user.id)
    return [OrganizationResponse.model_validate(org) for org in orgs]


@router.get("/{org_id}", response_model=OrganizationResponse)
async def get_org(
    org_id: uuid.UUID,
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
) -> OrganizationResponse:
    """Get details for a single organization (viewer+)."""
    org = await org_service.assert_org_role(
        org_id=org_id,
        user_id=current_user.id,
        minimum_role=OrgRole.VIEWER,
        is_platform_admin=current_user.is_platform_admin,
    )
    return OrganizationResponse.model_validate(org)


@router.patch("/{org_id}", response_model=OrganizationResponse)
async def update_org(
    org_id: uuid.UUID,
    payload: OrganizationUpdateRequest,
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
    session: DbSessionDep,
    client_ip: ClientIpDep,
) -> OrganizationResponse:
    """Update organization metadata (admin+)."""
    org = await org_service.update_org(
        org_id=org_id,
        actor_user_id=current_user.id,
        is_platform_admin=current_user.is_platform_admin,
        payload=payload,
        ip_address=client_ip,
    )
    await session.commit()
    return OrganizationResponse.model_validate(org)


@router.get("/{org_id}/members", response_model=list[OrgMemberResponse])
async def list_members(
    org_id: uuid.UUID,
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
) -> list[OrgMemberResponse]:
    """List organization members (admin+)."""
    return await org_service.list_members(
        org_id=org_id,
        actor_user_id=current_user.id,
        is_platform_admin=current_user.is_platform_admin,
    )


@router.post(
    "/{org_id}/members",
    response_model=OrgMemberResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_member(
    org_id: uuid.UUID,
    payload: MemberAddRequest,
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
    session: DbSessionDep,
    client_ip: ClientIpDep,
) -> OrgMemberResponse:
    """Add an existing user to the organization (admin+)."""
    member = await org_service.add_member(
        org_id=org_id,
        actor_user_id=current_user.id,
        is_platform_admin=current_user.is_platform_admin,
        payload=payload,
        ip_address=client_ip,
    )
    await session.commit()
    return member


@router.patch("/{org_id}/members/{user_id}", response_model=OrgMemberResponse)
async def update_member_role(
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    payload: MemberRoleUpdateRequest,
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
    session: DbSessionDep,
    client_ip: ClientIpDep,
) -> OrgMemberResponse:
    """Change a member's organization role (owner)."""
    membership = await org_service.update_member_role(
        org_id=org_id,
        target_user_id=user_id,
        actor_user_id=current_user.id,
        is_platform_admin=current_user.is_platform_admin,
        payload=payload,
        ip_address=client_ip,
    )
    await session.commit()
    return OrgMemberResponse(
        id=membership.id,
        organization_id=membership.organization_id,
        user_id=membership.user_id,
        role=membership.role,
        created_at=membership.created_at,
    )


@router.delete("/{org_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
    session: DbSessionDep,
    client_ip: ClientIpDep,
) -> Response:
    """Remove a member from the organization (owner)."""
    await org_service.remove_member(
        org_id=org_id,
        target_user_id=user_id,
        actor_user_id=current_user.id,
        is_platform_admin=current_user.is_platform_admin,
        ip_address=client_ip,
    )
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
