"""API tests for organization-scoped benchmark suite & run endpoints."""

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
from modelmesh.modules.benchmarks.models import BenchmarkSuite
from modelmesh.modules.organizations.models import Organization
from modelmesh.providers.mock import MockProvider
from modelmesh.providers.registry import ProviderRegistry


@pytest.fixture
async def bm_client(test_app: FastAPI) -> AsyncIterator[tuple[AsyncClient, uuid.UUID]]:
    org_id = uuid.uuid4()
    user = User(
        id=uuid.uuid4(),
        email="bench@acme.dev",
        full_name="Bench Dev",
        password_hash="hash",
        is_active=True,
        is_platform_admin=False,
    )
    suite = BenchmarkSuite(
        id=uuid.uuid4(),
        organization_id=org_id,
        name="Capitals",
        description="Exact match check",
        prompts_json=[
            {
                "prompt_id": "p1",
                "prompt": "Capital of France?",
                "evaluator": "exact_match",
                "expected_text": "Paris",
            }
        ],
        created_at=datetime.now(tz=UTC),
    )

    session = MagicMock()
    scalars_result = MagicMock()
    scalars_result.all.return_value = [suite]
    scalars_result.first.return_value = suite
    session.scalars = AsyncMock(return_value=scalars_result)
    session.add = MagicMock()
    session.flush = AsyncMock(return_value=None)
    session.commit = AsyncMock(return_value=None)

    org_service = MagicMock()
    org_service.assert_org_role = AsyncMock(
        return_value=Organization(id=org_id, name="Acme", slug="acme", status="active")
    )
    audit_service = MagicMock()
    audit_service.record = AsyncMock(return_value=None)

    registry = ProviderRegistry()
    registry.register(MockProvider(response_text="Paris"))
    test_app.state.provider_registry = registry

    test_app.dependency_overrides[get_current_user] = lambda: user
    test_app.dependency_overrides[get_db_session] = lambda: session
    test_app.dependency_overrides[get_org_service] = lambda: org_service
    test_app.dependency_overrides[get_audit_service] = lambda: audit_service

    transport = ASGITransport(app=test_app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, org_id


async def test_list_and_run_benchmark_suite(bm_client: tuple[AsyncClient, uuid.UUID]) -> None:
    client, org_id = bm_client

    suites_resp = await client.get(f"/api/v1/orgs/{org_id}/benchmarks/suites")
    assert suites_resp.status_code == 200
    suite_id = suites_resp.json()[0]["id"]

    run_resp = await client.post(
        f"/api/v1/orgs/{org_id}/benchmarks/runs",
        json={
            "suite_id": suite_id,
            "targets": [{"provider": "mock", "model": "mock-gpt-4o-mini"}],
        },
    )
    assert run_resp.status_code == 201
    data = run_resp.json()
    assert data["status"] == "completed"
    assert data["summaries"][0]["avg_score"] == 1.0
    assert data["summaries"][0]["exact_match_accuracy"] == 1.0


async def test_create_benchmark_suite(bm_client: tuple[AsyncClient, uuid.UUID]) -> None:
    client, org_id = bm_client
    resp = await client.post(
        f"/api/v1/orgs/{org_id}/benchmarks/suites",
        json={
            "name": "JSON Check",
            "description": "Validates required JSON keys",
            "prompts": [
                {
                    "prompt_id": "j1",
                    "prompt": "Return status ok as JSON",
                    "evaluator": "json_keys",
                    "required_json_keys": ["status"],
                }
            ],
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["name"] == "JSON Check"
    assert body["organization_id"] == str(org_id)
    assert len(body["prompts_json"]) == 1


async def test_run_benchmark_unknown_suite_returns_404(
    test_app: FastAPI, bm_client: tuple[AsyncClient, uuid.UUID]
) -> None:
    client, org_id = bm_client
    session = test_app.dependency_overrides[get_db_session]()
    scalars_result = MagicMock()
    scalars_result.first.return_value = None
    session.scalars = AsyncMock(return_value=scalars_result)

    resp = await client.post(
        f"/api/v1/orgs/{org_id}/benchmarks/runs",
        json={
            "suite_id": str(uuid.uuid4()),
            "targets": [{"provider": "mock", "model": "mock-gpt-4o-mini"}],
        },
    )
    assert resp.status_code == 404
