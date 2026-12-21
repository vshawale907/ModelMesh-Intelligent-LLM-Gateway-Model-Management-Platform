"""Repository layer for organization-scoped API key persistence."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from modelmesh.modules.api_keys.models import ApiKey


class ApiKeyRepositoryProtocol(Protocol):
    async def create(
        self,
        *,
        organization_id: uuid.UUID,
        created_by_user_id: uuid.UUID,
        name: str,
        key_prefix: str,
        key_hash: str,
        scopes: list[str],
        allowed_models: list[str] | None = None,
        rate_limit_rpm_override: int | None,
        rate_limit_tpm_override: int | None,
        expires_at: datetime | None,
    ) -> ApiKey: ...

    async def list_for_org(self, organization_id: uuid.UUID) -> list[ApiKey]: ...

    async def get_for_org(self, key_id: uuid.UUID, organization_id: uuid.UUID) -> ApiKey | None: ...

    async def get_by_prefix(self, key_prefix: str) -> ApiKey | None: ...


class SqlAlchemyApiKeyRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        *,
        organization_id: uuid.UUID,
        created_by_user_id: uuid.UUID,
        name: str,
        key_prefix: str,
        key_hash: str,
        scopes: list[str],
        allowed_models: list[str] | None = None,
        rate_limit_rpm_override: int | None,
        rate_limit_tpm_override: int | None,
        expires_at: datetime | None,
    ) -> ApiKey:
        record = ApiKey(
            organization_id=organization_id,
            created_by_user_id=created_by_user_id,
            name=name,
            key_prefix=key_prefix,
            key_hash=key_hash,
            scopes=list(scopes),
            allowed_models=list(allowed_models) if allowed_models is not None else None,
            rate_limit_rpm_override=rate_limit_rpm_override,
            rate_limit_tpm_override=rate_limit_tpm_override,
            expires_at=expires_at,
        )
        self._session.add(record)
        await self._session.flush()
        return record

    async def list_for_org(self, organization_id: uuid.UUID) -> list[ApiKey]:
        stmt = (
            select(ApiKey)
            .where(ApiKey.organization_id == organization_id)
            .order_by(ApiKey.created_at.desc())
        )
        return list((await self._session.scalars(stmt)).all())

    async def get_for_org(self, key_id: uuid.UUID, organization_id: uuid.UUID) -> ApiKey | None:
        stmt = select(ApiKey).where(
            ApiKey.id == key_id,
            ApiKey.organization_id == organization_id,
        )
        return (await self._session.scalars(stmt)).first()

    async def get_by_prefix(self, key_prefix: str) -> ApiKey | None:
        return (
            await self._session.scalars(select(ApiKey).where(ApiKey.key_prefix == key_prefix))
        ).first()
