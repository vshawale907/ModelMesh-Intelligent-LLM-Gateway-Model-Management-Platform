"""API tests for organization-scoped routing policy CRUD endpoints."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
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
from modelmesh.modules.organizations.models import Organization
from modelmesh.modules.routing.models import RoutingPolicyRecord


@pytest.fixture
async def routing_env(
    test_app: FastAPI,
) -> AsyncIterator[tuple[AsyncClient, uuid.UUID, RoutingPolicyRecord, MagicMock]]:
    org_id = uuid.uuid4()
    now = datetime.now(tz=UTC)
    user = User(
        id=uuid.uuid4(),
        email="ops@acme.dev",
        full_name="Ops Admin",
        password_hash="hash",
        is_active=True,
        is_platform_admin=False,
    )
    existing = RoutingPolicyRecord(
        id=uuid.uuid4(),
        organization_id=org_id,
        name="Primary Auto",
        alias="primary-auto",
        strategy="auto",
        task_type=None,
        explicit_provider=None,
        explicit_model=None,
        fallback_chain_json=[{"provider": "mock", "model": "mock-gpt-4o-mini"}],
        retry_max_attempts=2,
        timeout_ms=15_000,
        is_default=True,
        is_enabled=True,
        created_at=now,
        updated_at=now,
    )

    session = MagicMock()
    scalars_res = MagicMock()
    scalars_res.all.return_value = [existing]
    scalars_res.first.return_value = existing
    session.scalars = AsyncMock(return_value=scalars_res)

    def _simulate_add(obj: object) -> None:
        if isinstance(obj, RoutingPolicyRecord):
            obj.id = obj.id or uuid.uuid4()
            obj.created_at = obj.created_at or now
            obj.updated_at = obj.updated_at or now

    session.add = MagicMock(side_effect=_simulate_add)
    session.delete = AsyncMock(return_value=None)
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


async def test_routing_policy_crud_lifecycle(
    routing_env: tuple[AsyncClient, uuid.UUID, RoutingPolicyRecord, MagicMock],
) -> None:
    client, org_id, existing, _ = routing_env

    listed = await client.get(f"/api/v1/orgs/{org_id}/routing-policies")
    assert listed.status_code == 200
    assert listed.json()[0]["alias"] == "primary-auto"

    created = await client.post(
        f"/api/v1/orgs/{org_id}/routing-policies",
        json={
            "name": "Lowest Cost Coding",
            "alias": "Code-Cheap",
            "strategy": "cost_aware",
            "task_type": "coding",
            "fallback_chain": [{"provider": "mock", "model": "mock-fallback-fast"}],
            "retry_max_attempts": 1,
            "timeout_ms": 10_000,
        },
    )
    assert created.status_code == 201
    assert created.json()["alias"] == "code-cheap"
    assert created.json()["task_type"] == "coding"

    updated = await client.patch(
        f"/api/v1/orgs/{org_id}/routing-policies/{existing.id}",
        json={"retry_max_attempts": 3, "is_enabled": False},
    )
    assert updated.status_code == 200
    assert updated.json()["retry_max_attempts"] == 3
    assert updated.json()["is_enabled"] is False

    deleted = await client.delete(f"/api/v1/orgs/{org_id}/routing-policies/{existing.id}")
    assert deleted.status_code == 204


async def test_routing_policy_missing_returns_404(
    routing_env: tuple[AsyncClient, uuid.UUID, RoutingPolicyRecord, MagicMock],
) -> None:
    client, org_id, _, session = routing_env
    scalars_res = MagicMock()
    scalars_res.first.return_value = None
    session.scalars = AsyncMock(return_value=scalars_res)

    resp = await client.delete(f"/api/v1/orgs/{org_id}/routing-policies/{uuid.uuid4()}")
    assert resp.status_code == 404
