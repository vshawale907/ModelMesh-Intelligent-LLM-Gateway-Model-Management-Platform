"""API tests for health probes, middleware headers, CORS, and centralized error handling."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from fastapi import FastAPI
from httpx import AsyncClient

from modelmesh.core.exceptions import RateLimitExceededError


async def test_liveness_returns_200_with_security_and_request_id_headers(
    api_client: AsyncClient,
) -> None:
    response = await api_client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "ModelMesh",
        "environment": "testing",
    }
    assert response.headers["X-Request-Id"].startswith("req_")
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert response.headers["Cache-Control"] == "no-store"


async def test_preserves_valid_inbound_request_id(api_client: AsyncClient) -> None:
    response = await api_client.get(
        "/api/v1/health/live",
        headers={"X-Request-Id": "client-trace-12345"},
    )
    assert response.status_code == 200
    assert response.headers["X-Request-Id"] == "client-trace-12345"


async def test_replaces_unsafe_inbound_request_id(api_client: AsyncClient) -> None:
    response = await api_client.get(
        "/health/live",
        headers={"X-Request-Id": "bad id with spaces!"},
    )
    assert response.status_code == 200
    assert response.headers["X-Request-Id"].startswith("req_")


async def test_readiness_returns_200_when_dependencies_healthy(
    api_client: AsyncClient,
) -> None:
    response = await api_client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "checks": {"database": "ok", "redis": "ok"},
    }


async def test_readiness_returns_503_when_dependency_unavailable(
    api_client: AsyncClient,
    mock_redis_manager: MagicMock,
) -> None:
    mock_redis_manager.check_health = AsyncMock(return_value=False)
    response = await api_client.get("/health/ready")
    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "checks": {"database": "ok", "redis": "unavailable"},
    }


async def test_not_found_uses_safe_error_envelope(api_client: AsyncClient) -> None:
    response = await api_client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    body = response.json()
    assert body["error"]["code"] == "resource_not_found"
    assert body["error"]["request_id"] == response.headers["X-Request-Id"]


async def test_domain_and_unexpected_exceptions_return_safe_envelopes(
    test_app: FastAPI,
    api_client: AsyncClient,
) -> None:
    @test_app.get("/_test/rate-limit")
    async def _rate_limit() -> None:
        raise RateLimitExceededError("Too many requests.", retry_after_seconds=15)

    @test_app.get("/_test/boom")
    async def _boom() -> None:
        raise RuntimeError("sensitive internal db password=secret")

    rl_resp = await api_client.get("/_test/rate-limit")
    assert rl_resp.status_code == 429
    assert rl_resp.headers["Retry-After"] == "15"
    assert rl_resp.json()["error"]["code"] == "rate_limit_exceeded"
    assert rl_resp.json()["error"]["retry_after_seconds"] == 15

    boom_resp = await api_client.get("/_test/boom")
    assert boom_resp.status_code == 500
    boom_body = boom_resp.json()
    assert boom_body["error"]["code"] == "internal_error"
    assert "secret" not in boom_resp.text
    assert "RuntimeError" not in boom_resp.text


async def test_cors_allows_configured_origin_and_blocks_unknown_origin(
    api_client: AsyncClient,
) -> None:
    allowed = await api_client.options(
        "/health/live",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"

    blocked = await api_client.options(
        "/health/live",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert blocked.headers.get("access-control-allow-origin") is None
