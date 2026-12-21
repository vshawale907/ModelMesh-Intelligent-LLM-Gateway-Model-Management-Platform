"""Audit log service with mandatory recursive secret redaction."""

from __future__ import annotations

import uuid
from typing import Any

from modelmesh.core.logging import redact_value
from modelmesh.modules.audit.models import AuditLog
from modelmesh.modules.audit.repository import AuditRepositoryProtocol


class AuditService:
    """Records immutable, redacted administrative actions."""

    def __init__(self, repo: AuditRepositoryProtocol) -> None:
        self._repo = repo

    async def record(
        self,
        *,
        organization_id: uuid.UUID | None,
        actor_user_id: uuid.UUID | None,
        action: str,
        resource_type: str,
        resource_id: str,
        ip_address: str | None = None,
        diff: dict[str, Any] | None = None,
    ) -> AuditLog:
        sanitized = redact_value(diff or {})
        return await self._repo.add(
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            ip_address=ip_address,
            diff_redacted=sanitized if isinstance(sanitized, dict) else {},
        )

    async def list_for_org(
        self,
        organization_id: uuid.UUID,
        *,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[AuditLog], int]:
        bounded_limit = max(1, min(limit, 100))
        bounded_offset = max(0, offset)
        return await self._repo.list_for_org(
            organization_id,
            limit=bounded_limit,
            offset=bounded_offset,
        )
