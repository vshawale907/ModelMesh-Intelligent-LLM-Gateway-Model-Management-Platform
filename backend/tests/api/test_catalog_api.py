"""API tests for provider catalog health and model pricing management routes."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from modelmesh.api.deps import get_current_user, get_db_session
from modelmesh.modules.auth.models import User
from modelmesh.modules.catalog.models import Model, Provider
from modelmesh.providers.mock import MockProvider
from modelmesh.providers.registry import ProviderRegistry


def _user(*, is_admin: bool) -> User:
    return User(
        id=uuid.uuid4(),
        email="admin@acme.dev" if is_admin else "dev@acme.dev",
        full_name="Catalog User",
        password_hash="hash",
        is_active=True,
        is_platform_admin=is_admin,
    )


def _sample_provider_and_model() -> tuple[Provider, Model]:
    p = Provider(
        id=uuid.uuid4(),
        slug="mock",
        display_name="Mock Provider",
        base_url="http://localhost:0/mock",
        is_enabled=True,
        is_local=True,
        config_json={},
    )
    m = Model(
        id=uuid.uuid4(),
        provider_id=p.id,
        model_key="mock-gpt-4o-mini",
        display_name="Mock GPT-4o Mini",
        context_window=128_000,
        input_cost_micro_usd_per_1k=150,
        output_cost_micro_usd_per_1k=600,
        capabilities={"chat": True},
        is_enabled=True,
    )
    return p, m


@pytest.fixture
async def catalog_env(
    test_app: FastAPI,
) -> AsyncIterator[tuple[AsyncClient, FastAPI, Provider, Model, MagicMock]]:
    provider, model = _sample_provider_and_model()
    registry = ProviderRegistry()
    registry.register(MockProvider())
    test_app.state.provider_registry = registry

    session = MagicMock()
    scalars_res = MagicMock()
    scalars_res.all.return_value = [provider]
    session.scalars = AsyncMock(return_value=scalars_res)
    exec_res = MagicMock()
    exec_res.all.return_value = [(model, provider)]
    session.execute = AsyncMock(return_value=exec_res)
    session.get = AsyncMock(
        side_effect=lambda cls, pk: (
            provider
            if cls is Provider and pk == provider.id
            else (model if cls is Model and pk == model.id else None)
        )
    )
    session.commit = AsyncMock(return_value=None)

    test_app.dependency_overrides[get_current_user] = lambda: _user(is_admin=False)
    test_app.dependency_overrides[get_db_session] = lambda: session

    transport = ASGITransport(app=test_app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, test_app, provider, model, session


async def test_list_providers_and_models_merges_live_health(
    catalog_env: tuple[AsyncClient, FastAPI, Provider, Model, MagicMock],
) -> None:
    client, _, provider, model, _ = catalog_env

    prov_resp = await client.get("/api/v1/providers")
    assert prov_resp.status_code == 200
    items = prov_resp.json()
    assert len(items) == 1
    assert items[0]["id"] == str(provider.id)
    assert items[0]["healthy"] is True
    assert items[0]["capabilities"]["streaming"] is True

    model_resp = await client.get("/api/v1/models")
    assert model_resp.status_code == 200
    models = model_resp.json()
    assert models[0]["model_key"] == model.model_key
    assert models[0]["input_cost_micro_usd_per_1k"] == 150


async def test_non_admin_cannot_patch_provider_or_model(
    catalog_env: tuple[AsyncClient, FastAPI, Provider, Model, MagicMock],
) -> None:
    client, _, provider, model, _ = catalog_env
    assert (
        await client.patch(f"/api/v1/providers/{provider.id}", json={"is_enabled": False})
    ).status_code == 403
    assert (
        await client.patch(f"/api/v1/models/{model.id}", json={"is_enabled": False})
    ).status_code == 403


async def test_admin_updates_provider_and_model_and_missing_returns_404(
    catalog_env: tuple[AsyncClient, FastAPI, Provider, Model, MagicMock],
) -> None:
    client, test_app, provider, model, _ = catalog_env
    test_app.dependency_overrides[get_current_user] = lambda: _user(is_admin=True)

    p_resp = await client.patch(f"/api/v1/providers/{provider.id}", json={"is_enabled": False})
    assert p_resp.status_code == 200
    assert p_resp.json()["is_enabled"] is False

    m_resp = await client.patch(
        f"/api/v1/models/{model.id}",
        json={"input_cost_micro_usd_per_1k": 200, "output_cost_micro_usd_per_1k": 800},
    )
    assert m_resp.status_code == 200
    assert m_resp.json()["input_cost_micro_usd_per_1k"] == 200
    assert m_resp.json()["output_cost_micro_usd_per_1k"] == 800

    missing = await client.patch(f"/api/v1/models/{uuid.uuid4()}", json={"is_enabled": True})
    assert missing.status_code == 404
