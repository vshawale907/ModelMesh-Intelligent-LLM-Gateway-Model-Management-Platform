"""API tests for organization-scoped usage analytics summary and timeseries routes."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from modelmesh.api.deps import get_current_user, get_db_session, get_org_service
from modelmesh.modules.auth.models import User
from modelmesh.modules.organizations.models import Organization
from modelmesh.providers.mock import MockProvider
from modelmesh.providers.registry import ProviderRegistry


@pytest.fixture
async def usage_env(test_app: FastAPI) -> AsyncIterator[tuple[AsyncClient, uuid.UUID, MagicMock]]:
    org_id = uuid.uuid4()
    user = User(
        id=uuid.uuid4(),
        email="metrics@acme.dev",
        full_name="Metrics Viewer",
        password_hash="hash",
        is_active=True,
        is_platform_admin=False,
    )
    registry = ProviderRegistry()
    registry.register(MockProvider(healthy=True))
    test_app.state.provider_registry = registry

    agg_res = MagicMock()
    agg_res.one.return_value = (10, 9, 1, 1000, 500, 2500, 125.4, 2)
    prov_res = MagicMock()
    prov_res.all.return_value = [("mock", 10, 1500, 2500)]
    model_res = MagicMock()
    model_res.all.return_value = [("mock-gpt-4o-mini", 10, 1500, 2500)]
    ts_res = MagicMock()
    ts_res.all.return_value = [(datetime(2026, 12, 1, tzinfo=UTC), 4, 600, 900, 110.2)]

    session = MagicMock()
    session.execute = AsyncMock(side_effect=[agg_res, prov_res, model_res, ts_res])

    org_service = MagicMock()
    org_service.assert_org_role = AsyncMock(
        return_value=Organization(id=org_id, name="Acme", slug="acme", status="active")
    )

    test_app.dependency_overrides[get_current_user] = lambda: user
    test_app.dependency_overrides[get_db_session] = lambda: session
    test_app.dependency_overrides[get_org_service] = lambda: org_service

    transport = ASGITransport(app=test_app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, org_id, session


async def test_usage_summary_and_timeseries(
    usage_env: tuple[AsyncClient, uuid.UUID, MagicMock],
) -> None:
    client, org_id, _ = usage_env

    summary = await client.get(f"/api/v1/orgs/{org_id}/usage/summary?days=30")
    assert summary.status_code == 200
    body = summary.json()
    assert body["total_requests"] == 10
    assert body["successful_requests"] == 9
    assert body["failed_requests"] == 1
    assert body["total_tokens"] == 1500
    assert body["fallback_rate_pct"] == 20.0
    assert body["providers_healthy"] == 1
    assert body["providers_total"] == 1
    assert body["by_provider"][0]["provider"] == "mock"
    assert body["by_model"][0]["model"] == "mock-gpt-4o-mini"

    series = await client.get(f"/api/v1/orgs/{org_id}/usage/timeseries?days=14")
    assert series.status_code == 200
    ts_body = series.json()
    assert ts_body["days"] == 14
    assert ts_body["buckets"][0]["date"] == "2026-12-01"
    assert ts_body["buckets"][0]["requests"] == 4
