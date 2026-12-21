"""Thin HTTP routes for organization-scoped developer API keys."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, status

from modelmesh.api.deps import (
    ApiKeyServiceDep,
    ClientIpDep,
    CurrentUserDep,
    DbSessionDep,
    OrgServiceDep,
)
from modelmesh.modules.api_keys.schemas import (
    ApiKeyCreatedResponse,
    ApiKeyCreateRequest,
    ApiKeyResponse,
    ApiKeyUpdateRequest,
)
from modelmesh.modules.organizations.rbac import OrgRole

router = APIRouter(prefix="/orgs/{org_id}/api-keys", tags=["api-keys"])


@router.post("", response_model=ApiKeyCreatedResponse, status_code=status.HTTP_201_CREATED)
async def create_api_key(
    org_id: uuid.UUID,
    payload: ApiKeyCreateRequest,
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
    api_key_service: ApiKeyServiceDep,
    session: DbSessionDep,
    client_ip: ClientIpDep,
) -> ApiKeyCreatedResponse:
    """Create a developer API key (developer+). Plaintext secret is returned once."""
    await org_service.assert_org_role(
        org_id=org_id,
        user_id=current_user.id,
        minimum_role=OrgRole.DEVELOPER,
        is_platform_admin=current_user.is_platform_admin,
    )
    created = await api_key_service.create_key(
        organization_id=org_id,
        actor_user_id=current_user.id,
        payload=payload,
        ip_address=client_ip,
    )
    await session.commit()
    return created


@router.get("", response_model=list[ApiKeyResponse])
async def list_api_keys(
    org_id: uuid.UUID,
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
    api_key_service: ApiKeyServiceDep,
) -> list[ApiKeyResponse]:
    """List masked API keys for an organization (viewer+)."""
    await org_service.assert_org_role(
        org_id=org_id,
        user_id=current_user.id,
        minimum_role=OrgRole.VIEWER,
        is_platform_admin=current_user.is_platform_admin,
    )
    return await api_key_service.list_keys(organization_id=org_id)


@router.patch("/{key_id}", response_model=ApiKeyResponse)
async def update_api_key(
    org_id: uuid.UUID,
    key_id: uuid.UUID,
    payload: ApiKeyUpdateRequest,
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
    api_key_service: ApiKeyServiceDep,
    session: DbSessionDep,
    client_ip: ClientIpDep,
) -> ApiKeyResponse:
    """Update API key metadata, scopes, or rate-limit overrides (admin+)."""
    await org_service.assert_org_role(
        org_id=org_id,
        user_id=current_user.id,
        minimum_role=OrgRole.ADMIN,
        is_platform_admin=current_user.is_platform_admin,
    )
    updated = await api_key_service.update_key(
        key_id=key_id,
        organization_id=org_id,
        actor_user_id=current_user.id,
        payload=payload,
        ip_address=client_ip,
    )
    await session.commit()
    return updated


@router.post("/{key_id}/rotate", response_model=ApiKeyCreatedResponse)
async def rotate_api_key(
    org_id: uuid.UUID,
    key_id: uuid.UUID,
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
    api_key_service: ApiKeyServiceDep,
    session: DbSessionDep,
    client_ip: ClientIpDep,
) -> ApiKeyCreatedResponse:
    """Revoke the existing key and issue a replacement secret (developer+)."""
    await org_service.assert_org_role(
        org_id=org_id,
        user_id=current_user.id,
        minimum_role=OrgRole.DEVELOPER,
        is_platform_admin=current_user.is_platform_admin,
    )
    rotated = await api_key_service.rotate_key(
        key_id=key_id,
        organization_id=org_id,
        actor_user_id=current_user.id,
        ip_address=client_ip,
    )
    await session.commit()
    return rotated


@router.delete("/{key_id}", response_model=ApiKeyResponse)
async def revoke_api_key(
    org_id: uuid.UUID,
    key_id: uuid.UUID,
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
    api_key_service: ApiKeyServiceDep,
    session: DbSessionDep,
    client_ip: ClientIpDep,
) -> ApiKeyResponse:
    """Immediately revoke a developer API key (developer+)."""
    await org_service.assert_org_role(
        org_id=org_id,
        user_id=current_user.id,
        minimum_role=OrgRole.DEVELOPER,
        is_platform_admin=current_user.is_platform_admin,
    )
    revoked = await api_key_service.revoke_key(
        key_id=key_id,
        organization_id=org_id,
        actor_user_id=current_user.id,
        ip_address=client_ip,
    )
    await session.commit()
    return revoked
