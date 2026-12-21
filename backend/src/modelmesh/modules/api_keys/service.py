"""Developer API key lifecycle service: create, mask, update, rotate, revoke, and verify."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from modelmesh.core.config import Settings
from modelmesh.core.exceptions import (
    AuthenticationError,
    AuthorizationError,
    NotFoundError,
    ValidationError,
)
from modelmesh.core.security import (
    extract_api_key_prefix,
    generate_api_key,
    mask_api_key_prefix,
    verify_api_key_hash,
)
from modelmesh.modules.api_keys.models import ApiKey
from modelmesh.modules.api_keys.repository import ApiKeyRepositoryProtocol
from modelmesh.modules.api_keys.schemas import (
    ApiKeyCreatedResponse,
    ApiKeyCreateRequest,
    ApiKeyResponse,
    ApiKeyUpdateRequest,
)
from modelmesh.modules.audit.service import AuditService


def _to_response(record: ApiKey) -> ApiKeyResponse:
    return ApiKeyResponse(
        id=record.id,
        organization_id=record.organization_id,
        created_by_user_id=record.created_by_user_id,
        name=record.name,
        masked_key=mask_api_key_prefix(record.key_prefix),
        scopes=list(record.scopes),
        allowed_models=list(record.allowed_models) if record.allowed_models is not None else None,
        rate_limit_rpm_override=record.rate_limit_rpm_override,
        rate_limit_tpm_override=record.rate_limit_tpm_override,
        expires_at=record.expires_at,
        last_used_at=record.last_used_at,
        revoked_at=record.revoked_at,
        created_at=record.created_at,
    )


def _to_created_response(record: ApiKey, plaintext_key: str) -> ApiKeyCreatedResponse:
    base = _to_response(record)
    return ApiKeyCreatedResponse(**base.model_dump(), api_key=plaintext_key)


class ApiKeyService:
    """Manages HMAC-SHA256 hashed developer API keys scoped to an organization."""

    def __init__(
        self,
        repo: ApiKeyRepositoryProtocol,
        audit_service: AuditService,
        settings: Settings,
    ) -> None:
        self._repo = repo
        self._audit = audit_service
        self._settings = settings

    async def create_key(
        self,
        *,
        organization_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        payload: ApiKeyCreateRequest,
        ip_address: str | None = None,
    ) -> ApiKeyCreatedResponse:
        if payload.expires_at is not None and payload.expires_at <= datetime.now(tz=UTC):
            raise ValidationError("API key expiration timestamp must be in the future.")

        generated = generate_api_key(
            prefix=self._settings.api_key_prefix,
            hmac_secret=self._settings.api_key_hmac_secret.get_secret_value(),
        )
        record = await self._repo.create(
            organization_id=organization_id,
            created_by_user_id=actor_user_id,
            name=payload.name.strip(),
            key_prefix=generated.key_prefix,
            key_hash=generated.key_hash,
            scopes=payload.scopes,
            allowed_models=payload.allowed_models,
            rate_limit_rpm_override=payload.rate_limit_rpm_override,
            rate_limit_tpm_override=payload.rate_limit_tpm_override,
            expires_at=payload.expires_at,
        )
        await self._audit.record(
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            action="api_key.created",
            resource_type="api_key",
            resource_id=str(record.id),
            ip_address=ip_address,
            diff={
                "name": record.name,
                "masked_key": mask_api_key_prefix(record.key_prefix),
                "scopes": list(record.scopes),
                "allowed_models": record.allowed_models,
            },
        )
        return _to_created_response(record, generated.plaintext_key)

    async def list_keys(self, *, organization_id: uuid.UUID) -> list[ApiKeyResponse]:
        records = await self._repo.list_for_org(organization_id)
        return [_to_response(record) for record in records]

    async def update_key(
        self,
        *,
        key_id: uuid.UUID,
        organization_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        payload: ApiKeyUpdateRequest,
        ip_address: str | None = None,
    ) -> ApiKeyResponse:
        record = await self._repo.get_for_org(key_id, organization_id)
        if record is None:
            raise NotFoundError("API key not found.")

        changes: dict[str, object] = {}
        if payload.name is not None:
            record.name = payload.name.strip()
            changes["name"] = record.name
        if payload.scopes is not None:
            record.scopes = list(payload.scopes)
            changes["scopes"] = list(record.scopes)
        if "allowed_models" in payload.model_fields_set:
            record.allowed_models = (
                list(payload.allowed_models) if payload.allowed_models is not None else None
            )
            changes["allowed_models"] = record.allowed_models
        if payload.rate_limit_rpm_override is not None:
            record.rate_limit_rpm_override = payload.rate_limit_rpm_override
            changes["rate_limit_rpm_override"] = payload.rate_limit_rpm_override
        if payload.rate_limit_tpm_override is not None:
            record.rate_limit_tpm_override = payload.rate_limit_tpm_override
            changes["rate_limit_tpm_override"] = payload.rate_limit_tpm_override

        if changes:
            await self._audit.record(
                organization_id=organization_id,
                actor_user_id=actor_user_id,
                action="api_key.updated",
                resource_type="api_key",
                resource_id=str(record.id),
                ip_address=ip_address,
                diff=changes,
            )
        return _to_response(record)

    async def rotate_key(
        self,
        *,
        key_id: uuid.UUID,
        organization_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        ip_address: str | None = None,
    ) -> ApiKeyCreatedResponse:
        old_record = await self._repo.get_for_org(key_id, organization_id)
        if old_record is None:
            raise NotFoundError("API key not found.")
        if old_record.revoked_at is not None:
            raise ValidationError("Cannot rotate a revoked API key.")

        old_record.revoked_at = datetime.now(tz=UTC)
        generated = generate_api_key(
            prefix=self._settings.api_key_prefix,
            hmac_secret=self._settings.api_key_hmac_secret.get_secret_value(),
        )
        new_record = await self._repo.create(
            organization_id=organization_id,
            created_by_user_id=actor_user_id,
            name=old_record.name,
            key_prefix=generated.key_prefix,
            key_hash=generated.key_hash,
            scopes=list(old_record.scopes),
            allowed_models=(
                list(old_record.allowed_models) if old_record.allowed_models is not None else None
            ),
            rate_limit_rpm_override=old_record.rate_limit_rpm_override,
            rate_limit_tpm_override=old_record.rate_limit_tpm_override,
            expires_at=old_record.expires_at,
        )
        await self._audit.record(
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            action="api_key.rotated",
            resource_type="api_key",
            resource_id=str(new_record.id),
            ip_address=ip_address,
            diff={
                "replaced_key_id": str(old_record.id),
                "new_masked_key": mask_api_key_prefix(new_record.key_prefix),
            },
        )
        return _to_created_response(new_record, generated.plaintext_key)

    async def revoke_key(
        self,
        *,
        key_id: uuid.UUID,
        organization_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        ip_address: str | None = None,
    ) -> ApiKeyResponse:
        record = await self._repo.get_for_org(key_id, organization_id)
        if record is None:
            raise NotFoundError("API key not found.")
        if record.revoked_at is None:
            record.revoked_at = datetime.now(tz=UTC)
            await self._audit.record(
                organization_id=organization_id,
                actor_user_id=actor_user_id,
                action="api_key.revoked",
                resource_type="api_key",
                resource_id=str(record.id),
                ip_address=ip_address,
                diff={"masked_key": mask_api_key_prefix(record.key_prefix)},
            )
        return _to_response(record)

    async def verify_plaintext_key(self, plaintext_key: str) -> ApiKey:
        """Verify an incoming gateway Bearer API key in constant time."""
        prefix = extract_api_key_prefix(plaintext_key)
        if prefix is None:
            raise AuthenticationError("Invalid API key format.", code="invalid_api_key")

        record = await self._repo.get_by_prefix(prefix)
        if record is None:
            raise AuthenticationError("Invalid API key.", code="invalid_api_key")

        valid_hash = verify_api_key_hash(
            plaintext_key,
            record.key_hash,
            hmac_secret=self._settings.api_key_hmac_secret.get_secret_value(),
        )
        if not valid_hash:
            raise AuthenticationError("Invalid API key.", code="invalid_api_key")

        if record.revoked_at is not None:
            raise AuthenticationError("API key has been revoked.", code="api_key_revoked")

        now = datetime.now(tz=UTC)
        if record.expires_at is not None and record.expires_at <= now:
            raise AuthenticationError("API key has expired.", code="api_key_expired")

        record.last_used_at = now
        return record

    @staticmethod
    def assert_model_allowed(record: ApiKey, model: str) -> None:
        """Enforce per-key model allowlist when configured (None permits all org models)."""
        if record.allowed_models is None:
            return
        normalized = model.strip()
        if normalized not in record.allowed_models:
            raise AuthorizationError(
                f"This API key is not permitted to access model '{normalized}'.",
                code="model_not_permitted",
            )

    @staticmethod
    def assert_scope(record: ApiKey, required_scope: str) -> None:
        """Enforce per-key functional scope authorization (OWASP API5)."""
        if required_scope not in record.scopes:
            raise AuthorizationError(
                f"This API key lacks required scope '{required_scope}'.",
                code="insufficient_scope",
            )
