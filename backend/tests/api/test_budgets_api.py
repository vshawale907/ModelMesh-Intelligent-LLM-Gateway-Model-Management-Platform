"""API tests for organization-scoped budget CRUD endpoints."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from modelmesh.api.deps import (
    get_audit_service,
    get_current_user,
    get_db_session,
    get_org_service,
)
from modelmesh.modules.auth.models import User
from modelmesh.modules.budgets.models import Budget
from modelmesh.modules.organizations.models import Organization


@pytest.fixture
async def budget_env(
    test_app: FastAPI,
) -> AsyncIterator[tuple[AsyncClient, uuid.UUID, Budget, MagicMock]]:
    org_id = uuid.uuid4()
    now = datetime.now(tz=UTC)
    user = User(
        id=uuid.uuid4(),
        email="finops@acme.dev",
        full_name="FinOps Admin",
        password_hash="hash",
        is_active=True,
        is_platform_admin=False,
    )
    existing = Budget(
        id=uuid.uuid4(),
        organization_id=org_id,
        user_id=None,
        period="monthly",
        limit_micro_usd=50_000_000,
        spent_micro_usd=1_200_000,
        reserved_micro_usd=0,
        period_start=now,
        period_end=now + timedelta(days=30),
        hard_limit=True,
        alert_threshold_pct=80,
        created_at=now,
        updated_at=now,
    )

    session = MagicMock()
    scalars_res = MagicMock()
    scalars_res.all.return_value = [existing]
    scalars_res.first.return_value = existing
    session.scalars = AsyncMock(return_value=scalars_res)

    def _simulate_add(obj: object) -> None:
        if isinstance(obj, Budget):
            obj.id = obj.id or uuid.uuid4()
            obj.created_at = obj.created_at or now
            obj.updated_at = obj.updated_at or now

    session.add = MagicMock(side_effect=_simulate_add)
    session.flush = AsyncMock(return_value=None)
    session.commit = AsyncMock(return_value=None)

    org_service = MagicMock()
    org_service.assert_org_role = AsyncMock(
        return_value=Organization(id=org_id, name="Acme", slug="acme", status="active")
    )
    audit_service = MagicMock()
    audit_service.record = AsyncMock(return_value=None)

    test_app.dependency_overrides[get_current_user] = lambda: user
    test_app.dependency_overrides[get_db_session] = lambda: session
    test_app.dependency_overrides[get_org_service] = lambda: org_service
    test_app.dependency_overrides[get_audit_service] = lambda: audit_service

    transport = ASGITransport(app=test_app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, org_id, existing, session


async def test_budget_list_create_and_update(
    budget_env: tuple[AsyncClient, uuid.UUID, Budget, MagicMock],
) -> None:
    client, org_id, existing, _ = budget_env

    listed = await client.get(f"/api/v1/orgs/{org_id}/budgets")
    assert listed.status_code == 200
    assert listed.json()[0]["limit_micro_usd"] == 50_000_000

    daily = await client.post(
        f"/api/v1/orgs/{org_id}/budgets",
        json={"period": "daily", "limit_micro_usd": 5_000_000, "alert_threshold_pct": 90},
    )
    assert daily.status_code == 201
    assert daily.json()["period"] == "daily"
    assert daily.json()["alert_threshold_pct"] == 90

    monthly = await client.post(
        f"/api/v1/orgs/{org_id}/budgets",
        json={"period": "monthly", "limit_micro_usd": 20_000_000, "hard_limit": False},
    )
    assert monthly.status_code == 201
    assert monthly.json()["hard_limit"] is False

    updated = await client.patch(
        f"/api/v1/orgs/{org_id}/budgets/{existing.id}",
        json={"limit_micro_usd": 75_000_000, "hard_limit": False},
    )
    assert updated.status_code == 200
    assert updated.json()["limit_micro_usd"] == 75_000_000
    assert updated.json()["hard_limit"] is False


async def test_budget_update_missing_returns_404(
    budget_env: tuple[AsyncClient, uuid.UUID, Budget, MagicMock],
) -> None:
    client, org_id, _, session = budget_env
    scalars_res = MagicMock()
    scalars_res.first.return_value = None
    session.scalars = AsyncMock(return_value=scalars_res)

    resp = await client.patch(
        f"/api/v1/orgs/{org_id}/budgets/{uuid.uuid4()}",
        json={"limit_micro_usd": 1000},
    )
    assert resp.status_code == 404
