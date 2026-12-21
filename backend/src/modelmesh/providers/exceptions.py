"""Normalized provider exception hierarchy mapped safely to client responses."""

from __future__ import annotations

from modelmesh.core.exceptions import ModelMeshError


class ProviderError(ModelMeshError):
    """Base error raised by all provider adapters without leaking raw upstream secrets."""

    code: str = "provider_error"
    http_status: int = 502
    default_message: str = "Upstream LLM provider request failed."
    retryable: bool = False

    def __init__(
        self,
        message: str | None = None,
        *,
        provider: str,
        model: str | None = None,
        upstream_status: int | None = None,
        retryable: bool | None = None,
        code: str | None = None,
        http_status: int | None = None,
        retry_after_seconds: int | None = None,
    ) -> None:
        self.provider = provider
        self.model = model
        self.upstream_status = upstream_status
        self.retryable = self.__class__.retryable if retryable is None else retryable
        details: dict[str, object] = {"provider": provider}
        if model is not None:
            details["model"] = model
        super().__init__(
            message or self.default_message,
            code=code or self.__class__.code,
            http_status=http_status or self.__class__.http_status,
            details=details,
            retry_after_seconds=retry_after_seconds,
        )


class ProviderConfigurationError(ProviderError):
    """Missing credentials, disabled provider, or unsafe configuration."""

    code = "provider_not_configured"
    http_status = 503
    default_message = "The requested LLM provider is not properly configured."
    retryable = False


class ProviderAuthenticationError(ProviderError):
    """Upstream rejected the configured server-side provider credentials."""

    code = "provider_auth_failed"
    http_status = 502
    default_message = "Upstream provider authentication failed."
    retryable = False


class ProviderRateLimitError(ProviderError):
    """Upstream provider throttled requests (HTTP 429)."""

    code = "provider_rate_limited"
    http_status = 429
    default_message = "Upstream provider rate limit exceeded."
    retryable = True


class ProviderTimeoutError(ProviderError):
    """Upstream provider call exceeded its configured timeout budget."""

    code = "provider_timeout"
    http_status = 504
    default_message = "Upstream provider request timed out."
    retryable = True


class ProviderUnavailableError(ProviderError):
    """Upstream provider returned 5xx or encountered a transient network failure."""

    code = "provider_unavailable"
    http_status = 503
    default_message = "Upstream provider is temporarily unavailable."
    retryable = True


class ProviderBadRequestError(ProviderError):
    """Upstream rejected the request parameters or model identifier (400/404/422)."""

    code = "provider_bad_request"
    http_status = 400
    default_message = "Upstream provider rejected the request."
    retryable = False


class ProviderResponseError(ProviderError):
    """Upstream returned malformed, unparseable, or incomplete response data."""

    code = "provider_malformed_response"
    http_status = 502
    default_message = "Upstream provider returned an invalid response."
    retryable = False
