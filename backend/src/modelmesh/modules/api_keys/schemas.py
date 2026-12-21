"""Pydantic v2 DTOs for developer API key management."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

ALLOWED_API_KEY_SCOPES = frozenset({"chat:completions", "models:read"})


def _normalize_allowed_models(value: list[str] | None) -> list[str] | None:
    if value is None:
        return None
    unique = sorted({model.strip() for model in value if model.strip()})
    if not unique:
        raise ValueError("allowed_models must be null (all models) or a non-empty list.")
    if len(unique) > 64:
        raise ValueError("allowed_models may contain at most 64 entries.")
    return unique


class ApiKeyCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    scopes: list[str] = Field(default_factory=lambda: ["chat:completions", "models:read"])
    allowed_models: list[str] | None = None
    rate_limit_rpm_override: int | None = Field(default=None, ge=1, le=100_000)
    rate_limit_tpm_override: int | None = Field(default=None, ge=1, le=100_000_000)
    expires_at: datetime | None = None

    @field_validator("scopes")
    @classmethod
    def _validate_scopes(cls, value: list[str]) -> list[str]:
        unique = sorted({scope.strip() for scope in value if scope.strip()})
        if not unique:
            raise ValueError("At least one scope is required.")
        invalid = set(unique) - ALLOWED_API_KEY_SCOPES
        if invalid:
            raise ValueError(f"Unsupported API key scope(s): {sorted(invalid)}.")
        return unique

    @field_validator("allowed_models")
    @classmethod
    def _validate_allowed_models(cls, value: list[str] | None) -> list[str] | None:
        return _normalize_allowed_models(value)


class ApiKeyUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    scopes: list[str] | None = None
    allowed_models: list[str] | None = None
    rate_limit_rpm_override: int | None = Field(default=None, ge=1, le=100_000)
    rate_limit_tpm_override: int | None = Field(default=None, ge=1, le=100_000_000)

    @field_validator("scopes")
    @classmethod
    def _validate_scopes(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        unique = sorted({scope.strip() for scope in value if scope.strip()})
        if not unique:
            raise ValueError("At least one scope is required.")
        invalid = set(unique) - ALLOWED_API_KEY_SCOPES
        if invalid:
            raise ValueError(f"Unsupported API key scope(s): {sorted(invalid)}.")
        return unique

    @field_validator("allowed_models")
    @classmethod
    def _validate_allowed_models(cls, value: list[str] | None) -> list[str] | None:
        return _normalize_allowed_models(value)


class ApiKeyResponse(BaseModel):
    """Public metadata view of an API key. Never contains hash or plaintext secret."""

    id: uuid.UUID
    organization_id: uuid.UUID
    created_by_user_id: uuid.UUID
    name: str
    masked_key: str
    scopes: list[str]
    allowed_models: list[str] | None
    rate_limit_rpm_override: int | None
    rate_limit_tpm_override: int | None
    expires_at: datetime | None
    last_used_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime


class ApiKeyCreatedResponse(ApiKeyResponse):
    """Returned strictly once on key creation or rotation."""

    api_key: str
