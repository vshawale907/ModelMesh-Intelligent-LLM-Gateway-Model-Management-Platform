"""Domain exception hierarchy mapped safely to HTTP responses in api/errors.py."""

from __future__ import annotations

from typing import Any


class ModelMeshError(Exception):
    """Base domain exception with a safe, client-facing error envelope payload."""

    code: str = "internal_error"
    http_status: int = 500
    default_message: str = "An unexpected error occurred."

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        http_status: int | None = None,
        details: dict[str, Any] | None = None,
        retry_after_seconds: int | None = None,
    ) -> None:
        self.message = message or self.default_message
        self.code = code or self.__class__.code
        self.http_status = http_status or self.__class__.http_status
        self.details = details or {}
        self.retry_after_seconds = retry_after_seconds
        super().__init__(self.message)


class ValidationError(ModelMeshError):
    code = "validation_error"
    http_status = 400
    default_message = "The request payload is invalid."


class AuthenticationError(ModelMeshError):
    code = "authentication_failed"
    http_status = 401
    default_message = "Authentication credentials are missing or invalid."


class AuthorizationError(ModelMeshError):
    code = "permission_denied"
    http_status = 403
    default_message = "You do not have permission to perform this action."


class NotFoundError(ModelMeshError):
    code = "resource_not_found"
    http_status = 404
    default_message = "The requested resource was not found."


class ConflictError(ModelMeshError):
    code = "resource_conflict"
    http_status = 409
    default_message = "The operation conflicts with existing resource state."


class RateLimitExceededError(ModelMeshError):
    code = "rate_limit_exceeded"
    http_status = 429
    default_message = "Rate limit exceeded. Please retry later."


class BudgetExceededError(ModelMeshError):
    code = "budget_exceeded"
    http_status = 402
    default_message = "Organization or user budget limit exceeded."


class ServiceUnavailableError(ModelMeshError):
    code = "service_unavailable"
    http_status = 503
    default_message = "A required backend dependency is currently unavailable."
