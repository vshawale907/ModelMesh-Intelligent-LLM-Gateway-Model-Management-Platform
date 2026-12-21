"""Shared async HTTP error-normalization helpers for HTTPX-based provider adapters."""

from __future__ import annotations

import httpx

from modelmesh.providers.exceptions import (
    ProviderAuthenticationError,
    ProviderBadRequestError,
    ProviderError,
    ProviderRateLimitError,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)


def parse_retry_after(header_value: str | None) -> int | None:
    """Parse an integer Retry-After header safely, returning None if absent/invalid."""
    if not header_value:
        return None
    stripped = header_value.strip()
    if stripped.isdigit():
        seconds = int(stripped)
        return max(0, min(seconds, 3600))
    return None


def map_http_error(
    *,
    provider: str,
    model: str | None,
    response: httpx.Response,
) -> ProviderError:
    """Convert an upstream non-2xx HTTP response into a safe internal ProviderError.

    Never copies raw upstream response bodies into client-visible messages to avoid
    leaking echoed credentials, internal hostnames, or provider stack traces.
    """
    status = response.status_code
    retry_after = parse_retry_after(response.headers.get("Retry-After"))

    if status in {401, 403}:
        return ProviderAuthenticationError(
            provider=provider,
            model=model,
            upstream_status=status,
        )
    if status == 429:
        return ProviderRateLimitError(
            provider=provider,
            model=model,
            upstream_status=status,
            retry_after_seconds=retry_after,
        )
    if status in {400, 404, 422}:
        return ProviderBadRequestError(
            provider=provider,
            model=model,
            upstream_status=status,
        )
    if status >= 500:
        return ProviderUnavailableError(
            provider=provider,
            model=model,
            upstream_status=status,
            retry_after_seconds=retry_after,
        )
    return ProviderError(
        f"Upstream provider returned unexpected status {status}.",
        provider=provider,
        model=model,
        upstream_status=status,
        retryable=False,
    )


def map_transport_error(
    *,
    provider: str,
    model: str | None,
    exc: httpx.HTTPError,
) -> ProviderError:
    """Convert HTTPX timeouts and transport failures into normalized ProviderError types."""
    if isinstance(exc, httpx.TimeoutException):
        return ProviderTimeoutError(provider=provider, model=model)
    return ProviderUnavailableError(
        "Unable to reach upstream LLM provider.",
        provider=provider,
        model=model,
    )


def parse_json_object(
    *,
    provider: str,
    model: str | None,
    response: httpx.Response,
) -> dict[str, object]:
    """Decode an upstream response strictly as a JSON object."""
    try:
        payload = response.json()
    except ValueError as exc:
        raise ProviderResponseError(
            "Upstream provider returned invalid JSON.",
            provider=provider,
            model=model,
            upstream_status=response.status_code,
        ) from exc
    if not isinstance(payload, dict):
        raise ProviderResponseError(
            "Upstream provider returned an unexpected JSON structure.",
            provider=provider,
            model=model,
            upstream_status=response.status_code,
        )
    return payload
