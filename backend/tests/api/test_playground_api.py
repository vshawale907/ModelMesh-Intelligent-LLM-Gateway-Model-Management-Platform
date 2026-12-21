"""API tests for the developer playground chat execution route."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from modelmesh.api.deps import get_current_user, get_db_session, get_org_service
from modelmesh.modules.api_keys.models import ApiKey
from modelmesh.modules.audit.models import Request, RequestAttempt
from modelmesh.modules.auth.models import User
from modelmesh.modules.catalog.models import Model, Provider
from modelmesh.modules.organizations.models import Organization
from modelmesh.providers.mock import MockProvider
from modelmesh.providers.registry import ProviderRegistry


@pytest.fixture
async def pg_env(test_app: FastAPI) -> AsyncIterator[tuple[AsyncClient, uuid.UUID, MagicMock]]:
    org_id = uuid.uuid4()
    now = datetime.now(tz=UTC)
    user = User(
        id=uuid.uuid4(),
        email="dev@acme.dev",
        full_name="Playground Dev",
        password_hash="hash",
        is_active=True,
        is_platform_admin=False,
    )
    api_key = ApiKey(
        id=uuid.uuid4(),
        organization_id=org_id,
        created_by_user_id=user.id,
        name="PG Key",
        key_prefix="mm_live_aabbccdd",
        key_hash="0" * 64,
        scopes=["chat:completions"],
        created_at=now,
    )
    provider = Provider(
        id=uuid.uuid4(),
        slug="mock",
        display_name="Mock",
        base_url="http://localhost:0/mock",
        is_enabled=True,
        is_local=True,
        config_json={},
    )
    model = Model(
        id=uuid.uuid4(),
        provider_id=provider.id,
        model_key="mock-gpt-4o-mini",
        display_name="Mock GPT-4o Mini",
        context_window=128_000,
        input_cost_micro_usd_per_1k=150,
        output_cost_micro_usd_per_1k=600,
        capabilities={"chat": True},
        is_enabled=True,
    )

    registry = ProviderRegistry()
    registry.register(MockProvider(response_text="Playground ok"))
    test_app.state.provider_registry = registry

    key_res = MagicMock()
    key_res.first.return_value = api_key
    policy_res = MagicMock()
    policy_res.first.return_value = None
    budget_res = MagicMock()
    budget_res.all.return_value = []

    exec_res = MagicMock()
    exec_res.all.return_value = [(model, provider)]

    session = MagicMock()
    session.scalars = AsyncMock(side_effect=[key_res, policy_res, budget_res])
    session.execute = AsyncMock(return_value=exec_res)

    def _simulate_add(obj: object) -> None:
        if isinstance(obj, (Request, RequestAttempt)):
            obj.id = obj.id or uuid.uuid4()

    session.add = MagicMock(side_effect=_simulate_add)
    session.flush = AsyncMock(return_value=None)
    session.commit = AsyncMock(return_value=None)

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


async def test_playground_chat_executes_and_returns_attempt_trace(
    pg_env: tuple[AsyncClient, uuid.UUID, MagicMock],
) -> None:
    client, org_id, _ = pg_env
    resp = await client.post(
        f"/api/v1/orgs/{org_id}/playground/chat",
        json={"mode": "auto", "prompt": "Test playground routing", "max_tokens": 64},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["provider"] == "mock"
    assert body["model"] == "mock-gpt-4o-mini"
    assert body["content"] == "Playground ok"
    assert body["fallback_used"] is False
    assert len(body["attempts"]) == 1


async def test_playground_requires_active_api_key(
    pg_env: tuple[AsyncClient, uuid.UUID, MagicMock],
) -> None:
    client, org_id, session = pg_env
    empty_res = MagicMock()
    empty_res.first.return_value = None
    session.scalars = AsyncMock(return_value=empty_res)

    resp = await client.post(
        f"/api/v1/orgs/{org_id}/playground/chat",
        json={"mode": "auto", "prompt": "Hello"},
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "api_key_required"
