"""Repository layer for Organization and OrgMembership persistence."""

from __future__ import annotations

import uuid
from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from modelmesh.modules.auth.models import User
from modelmesh.modules.organizations.models import Organization, OrgMembership


class OrganizationRepositoryProtocol(Protocol):
    async def get_by_id(self, org_id: uuid.UUID) -> Organization | None: ...

    async def get_by_slug(self, slug: str) -> Organization | None: ...

    async def create(self, *, name: str, slug: str) -> Organization: ...

    async def list_for_user(self, user_id: uuid.UUID) -> list[Organization]: ...

    async def get_membership(
        self,
        org_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> OrgMembership | None: ...

    async def list_members(self, org_id: uuid.UUID) -> list[tuple[OrgMembership, User]]: ...

    async def add_membership(
        self,
        *,
        org_id: uuid.UUID,
        user_id: uuid.UUID,
        role: str,
    ) -> OrgMembership: ...

    async def delete_membership(self, membership: OrgMembership) -> None: ...

    async def count_owners(self, org_id: uuid.UUID) -> int: ...

    async def get_user_by_email(self, email: str) -> User | None: ...


class SqlAlchemyOrganizationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(self, org_id: uuid.UUID) -> Organization | None:
        return await self._session.get(Organization, org_id)

    async def get_by_slug(self, slug: str) -> Organization | None:
        return (
            await self._session.scalars(select(Organization).where(Organization.slug == slug))
        ).first()

    async def create(self, *, name: str, slug: str) -> Organization:
        org = Organization(name=name, slug=slug, status="active")
        self._session.add(org)
        await self._session.flush()
        return org

    async def list_for_user(self, user_id: uuid.UUID) -> list[Organization]:
        stmt = (
            select(Organization)
            .join(OrgMembership, OrgMembership.organization_id == Organization.id)
            .where(OrgMembership.user_id == user_id)
            .order_by(Organization.created_at.desc())
        )
        return list((await self._session.scalars(stmt)).all())

    async def get_membership(
        self,
        org_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> OrgMembership | None:
        stmt = select(OrgMembership).where(
            OrgMembership.organization_id == org_id,
            OrgMembership.user_id == user_id,
        )
        return (await self._session.scalars(stmt)).first()

    async def list_members(self, org_id: uuid.UUID) -> list[tuple[OrgMembership, User]]:
        stmt = (
            select(OrgMembership, User)
            .join(User, User.id == OrgMembership.user_id)
            .where(OrgMembership.organization_id == org_id)
            .order_by(OrgMembership.created_at.asc())
        )
        rows = (await self._session.execute(stmt)).all()
        return [(row[0], row[1]) for row in rows]

    async def add_membership(
        self,
        *,
        org_id: uuid.UUID,
        user_id: uuid.UUID,
        role: str,
    ) -> OrgMembership:
        membership = OrgMembership(organization_id=org_id, user_id=user_id, role=role)
        self._session.add(membership)
        await self._session.flush()
        return membership

    async def delete_membership(self, membership: OrgMembership) -> None:
        await self._session.delete(membership)
        await self._session.flush()

    async def count_owners(self, org_id: uuid.UUID) -> int:
        stmt = (
            select(func.count())
            .select_from(OrgMembership)
            .where(OrgMembership.organization_id == org_id, OrgMembership.role == "owner")
        )
        return int(await self._session.scalar(stmt) or 0)

    async def get_user_by_email(self, email: str) -> User | None:
        normalized = email.strip().lower()
        return (
            await self._session.scalars(select(User).where(func.lower(User.email) == normalized))
        ).first()
