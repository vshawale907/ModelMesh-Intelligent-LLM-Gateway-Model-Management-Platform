"""Organization & membership service with strict tenant isolation and RBAC."""

from __future__ import annotations

import uuid

from modelmesh.core.exceptions import ConflictError, NotFoundError
from modelmesh.modules.audit.service import AuditService
from modelmesh.modules.organizations.models import Organization, OrgMembership
from modelmesh.modules.organizations.rbac import OrgRole, require_role
from modelmesh.modules.organizations.repository import OrganizationRepositoryProtocol
from modelmesh.modules.organizations.schemas import (
    MemberAddRequest,
    MemberRoleUpdateRequest,
    OrganizationCreateRequest,
    OrganizationUpdateRequest,
    OrgMemberResponse,
)


class OrganizationService:
    """Business logic for tenant organizations and RBAC memberships."""

    def __init__(
        self,
        repo: OrganizationRepositoryProtocol,
        audit_service: AuditService,
    ) -> None:
        self._repo = repo
        self._audit = audit_service

    async def assert_org_role(
        self,
        *,
        org_id: uuid.UUID,
        user_id: uuid.UUID,
        minimum_role: OrgRole,
        is_platform_admin: bool = False,
    ) -> Organization:
        """Verify org existence and caller membership/role without leaking cross-tenant IDs."""
        org = await self._repo.get_by_id(org_id)
        if org is None:
            raise NotFoundError("Organization not found.")

        membership = await self._repo.get_membership(org_id, user_id)
        if membership is None and not is_platform_admin:
            # Return 404 to avoid leaking existence of other tenants (OWASP API1).
            raise NotFoundError("Organization not found.")

        require_role(
            membership.role if membership is not None else None,
            minimum_role,
            is_platform_admin=is_platform_admin,
        )
        return org

    async def create_org(
        self,
        payload: OrganizationCreateRequest,
        *,
        creator_user_id: uuid.UUID,
        ip_address: str | None = None,
    ) -> Organization:
        existing = await self._repo.get_by_slug(payload.slug)
        if existing is not None:
            raise ConflictError("An organization with this slug already exists.")

        org = await self._repo.create(name=payload.name.strip(), slug=payload.slug)
        await self._repo.add_membership(
            org_id=org.id,
            user_id=creator_user_id,
            role=OrgRole.OWNER.value,
        )
        await self._audit.record(
            organization_id=org.id,
            actor_user_id=creator_user_id,
            action="organization.created",
            resource_type="organization",
            resource_id=str(org.id),
            ip_address=ip_address,
            diff={"name": org.name, "slug": org.slug},
        )
        return org

    async def list_user_orgs(self, user_id: uuid.UUID) -> list[Organization]:
        return await self._repo.list_for_user(user_id)

    async def update_org(
        self,
        *,
        org_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        is_platform_admin: bool,
        payload: OrganizationUpdateRequest,
        ip_address: str | None = None,
    ) -> Organization:
        org = await self.assert_org_role(
            org_id=org_id,
            user_id=actor_user_id,
            minimum_role=OrgRole.ADMIN,
            is_platform_admin=is_platform_admin,
        )
        changes: dict[str, str] = {}
        if payload.name is not None:
            org.name = payload.name.strip()
            changes["name"] = org.name
        if payload.status is not None:
            org.status = payload.status
            changes["status"] = org.status

        if changes:
            await self._audit.record(
                organization_id=org.id,
                actor_user_id=actor_user_id,
                action="organization.updated",
                resource_type="organization",
                resource_id=str(org.id),
                ip_address=ip_address,
                diff=changes,
            )
        return org

    async def list_members(
        self,
        *,
        org_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        is_platform_admin: bool,
    ) -> list[OrgMemberResponse]:
        await self.assert_org_role(
            org_id=org_id,
            user_id=actor_user_id,
            minimum_role=OrgRole.ADMIN,
            is_platform_admin=is_platform_admin,
        )
        rows = await self._repo.list_members(org_id)
        return [
            OrgMemberResponse(
                id=membership.id,
                organization_id=membership.organization_id,
                user_id=membership.user_id,
                role=membership.role,
                created_at=membership.created_at,
                email=user.email,
                full_name=user.full_name,
            )
            for membership, user in rows
        ]

    async def add_member(
        self,
        *,
        org_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        is_platform_admin: bool,
        payload: MemberAddRequest,
        ip_address: str | None = None,
    ) -> OrgMemberResponse:
        await self.assert_org_role(
            org_id=org_id,
            user_id=actor_user_id,
            minimum_role=OrgRole.ADMIN,
            is_platform_admin=is_platform_admin,
        )
        target_user = await self._repo.get_user_by_email(payload.email)
        if target_user is None:
            raise NotFoundError(
                "No registered ModelMesh user found for that email. "
                "Ask them to register an account first."
            )

        existing = await self._repo.get_membership(org_id, target_user.id)
        if existing is not None:
            raise ConflictError("User is already a member of this organization.")

        membership = await self._repo.add_membership(
            org_id=org_id,
            user_id=target_user.id,
            role=payload.role.value,
        )
        await self._audit.record(
            organization_id=org_id,
            actor_user_id=actor_user_id,
            action="organization.member_added",
            resource_type="org_membership",
            resource_id=str(membership.id),
            ip_address=ip_address,
            diff={"user_id": str(target_user.id), "role": payload.role.value},
        )
        return OrgMemberResponse(
            id=membership.id,
            organization_id=membership.organization_id,
            user_id=membership.user_id,
            role=membership.role,
            created_at=membership.created_at,
            email=target_user.email,
            full_name=target_user.full_name,
        )

    async def update_member_role(
        self,
        *,
        org_id: uuid.UUID,
        target_user_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        is_platform_admin: bool,
        payload: MemberRoleUpdateRequest,
        ip_address: str | None = None,
    ) -> OrgMembership:
        await self.assert_org_role(
            org_id=org_id,
            user_id=actor_user_id,
            minimum_role=OrgRole.OWNER,
            is_platform_admin=is_platform_admin,
        )
        membership = await self._repo.get_membership(org_id, target_user_id)
        if membership is None:
            raise NotFoundError("Organization member not found.")

        if membership.role == OrgRole.OWNER.value and payload.role != OrgRole.OWNER:
            owner_count = await self._repo.count_owners(org_id)
            if owner_count <= 1:
                raise ConflictError("Cannot demote the last owner of an organization.")

        previous_role = membership.role
        membership.role = payload.role.value
        await self._audit.record(
            organization_id=org_id,
            actor_user_id=actor_user_id,
            action="organization.member_role_updated",
            resource_type="org_membership",
            resource_id=str(membership.id),
            ip_address=ip_address,
            diff={
                "user_id": str(target_user_id),
                "previous_role": previous_role,
                "new_role": payload.role.value,
            },
        )
        return membership

    async def remove_member(
        self,
        *,
        org_id: uuid.UUID,
        target_user_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        is_platform_admin: bool,
        ip_address: str | None = None,
    ) -> None:
        await self.assert_org_role(
            org_id=org_id,
            user_id=actor_user_id,
            minimum_role=OrgRole.OWNER,
            is_platform_admin=is_platform_admin,
        )
        membership = await self._repo.get_membership(org_id, target_user_id)
        if membership is None:
            raise NotFoundError("Organization member not found.")

        if membership.role == OrgRole.OWNER.value:
            owner_count = await self._repo.count_owners(org_id)
            if owner_count <= 1:
                raise ConflictError("Cannot remove the last owner of an organization.")

        await self._repo.delete_membership(membership)
        await self._audit.record(
            organization_id=org_id,
            actor_user_id=actor_user_id,
            action="organization.member_removed",
            resource_type="org_membership",
            resource_id=str(membership.id),
            ip_address=ip_address,
            diff={"user_id": str(target_user_id)},
        )
