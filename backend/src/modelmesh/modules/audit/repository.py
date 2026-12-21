"""Repository layer for management audit log persistence and queries."""

from __future__ import annotations

import uuid
from typing import Any, Protocol

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from modelmesh.modules.audit.models import AuditLog


class AuditRepositoryProtocol(Protocol):
    async def add(
        self,
        *,
        organization_id: uuid.UUID | None,
        actor_user_id: uuid.UUID | None,
        action: str,
        resource_type: str,
        resource_id: str,
        ip_address: str | None,
        diff_redacted: dict[str, Any],
    ) -> AuditLog: ...

    async def list_for_org(
        self,
        organization_id: uuid.UUID,
        *,
        limit: int,
        offset: int,
    ) -> tuple[list[AuditLog], int]: ...


class SqlAlchemyAuditRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(
        self,
        *,
        organization_id: uuid.UUID | None,
        actor_user_id: uuid.UUID | None,
        action: str,
        resource_type: str,
        resource_id: str,
        ip_address: str | None,
        diff_redacted: dict[str, Any],
    ) -> AuditLog:
        entry = AuditLog(
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            ip_address=ip_address,
            diff_redacted=diff_redacted,
        )
        self._session.add(entry)
        await self._session.flush()
        return entry

    async def list_for_org(
        self,
        organization_id: uuid.UUID,
        *,
        limit: int,
        offset: int,
    ) -> tuple[list[AuditLog], int]:
        total = int(
            await self._session.scalar(
                select(func.count())
                .select_from(AuditLog)
                .where(AuditLog.organization_id == organization_id)
            )
            or 0
        )
        stmt = (
            select(AuditLog)
            .where(AuditLog.organization_id == organization_id)
            .order_by(AuditLog.created_at.desc())
            .limit(limit)
            .offset(offset)
        )
        items = list((await self._session.scalars(stmt)).all())
        return items, total
