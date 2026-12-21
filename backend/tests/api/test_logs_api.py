"""API tests for organization-scoped request history and attempt detail routes."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from modelmesh.api.deps import get_current_user, get_db_session, get_org_service
from modelmesh.modules.audit.models import Request, RequestAttempt
from modelmesh.modules.auth.models import User
from modelmesh.modules.organizations.models import Organization


@pytest.fixture
async def logs_env(
    test_app: FastAPI,
) -> AsyncIterator[tuple[AsyncClient, uuid.UUID, Request, MagicMock]]:
    org_id = uuid.uuid4()
    now = datetime.now(tz=UTC)
    user = User(
        id=uuid.uuid4(),
        email="sre@acme.dev",
        full_name="SRE Viewer",
        password_hash="hash",
        is_active=True,
        is_platform_admin=False,
    )
    gw_req = Request(
        id=uuid.uuid4(),
        request_id="req_trace_1",
        organization_id=org_id,
        user_id=user.id,
        api_key_id=uuid.uuid4(),
        requested_model="auto",
        final_provider="mock",
        final_model="mock-gpt-4o-mini",
        status="succeeded",
        http_status=200,
        fallback_used=True,
        attempt_count=2,
        latency_ms=85,
        prompt_tokens=12,
        completion_tokens=8,
        cost_micro_usd=42,
        error_code=None,
        metadata_redacted={"strategy": "auto"},
        created_at=now,
    )
    attempt = RequestAttempt(
        id=uuid.uuid4(),
        gateway_request_id=gw_req.id,
        model_id=None,
        attempt_number=1,
        provider_slug="openai",
        model_key="gpt-4o-mini",
        outcome="rate_limit",
        http_status=429,
        latency_ms=40,
        error_class="ProviderRateLimitError",
        error_message_safe="Rate limited",
        is_retry=False,
        is_fallback=False,
        created_at=now,
    )

    session = MagicMock()
    session.scalar = AsyncMock(return_value=1)
    list_res = MagicMock()
    list_res.all.return_value = [gw_req]
    detail_res = MagicMock()
    detail_res.first.return_value = gw_req
    attempts_res = MagicMock()
    attempts_res.all.return_value = [attempt]
    session.scalars = AsyncMock(side_effect=[list_res, detail_res, attempts_res])

    org_service = MagicMock()
    org_service.assert_org_role = AsyncMock(
        return_value=Organization(id=org_id, name="Acme", slug="acme", status="active")
    )

    test_app.dependency_overrides[get_current_user] = lambda: user
    test_app.dependency_overrides[get_db_session] = lambda: session
    test_app.dependency_overrides[get_org_service] = lambda: org_service

    transport = ASGITransport(app=test_app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, org_id, gw_req, session


async def test_list_and_inspect_request_with_attempts(
    logs_env: tuple[AsyncClient, uuid.UUID, Request, MagicMock],
) -> None:
    client, org_id, gw_req, _ = logs_env

    listed = await client.get(
        f"/api/v1/orgs/{org_id}/logs/requests?status=succeeded&fallback_only=true"
    )
    assert listed.status_code == 200
    body = listed.json()
    assert body["total"] == 1
    assert body["items"][0]["request_id"] == gw_req.request_id

    detail = await client.get(f"/api/v1/orgs/{org_id}/logs/requests/{gw_req.request_id}")
    assert detail.status_code == 200
    detail_body = detail.json()
    assert detail_body["fallback_used"] is True
    assert len(detail_body["attempts"]) == 1
    assert detail_body["attempts"][0]["outcome"] == "rate_limit"


async def test_unknown_request_id_returns_404(
    logs_env: tuple[AsyncClient, uuid.UUID, Request, MagicMock],
) -> None:
    client, org_id, _, session = logs_env
    missing = MagicMock()
    missing.first.return_value = None
    session.scalars = AsyncMock(return_value=missing)

    resp = await client.get(f"/api/v1/orgs/{org_id}/logs/requests/req_missing")
    assert resp.status_code == 404
