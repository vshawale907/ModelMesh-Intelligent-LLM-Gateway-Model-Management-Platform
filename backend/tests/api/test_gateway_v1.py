"""API tests for public OpenAI-compatible /v1/chat/completions and /v1/models endpoints."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from modelmesh.api.deps import get_db_session
from modelmesh.api.v1.chat import (
    get_authenticated_api_key,
    get_gateway_budget_service,
    get_idempotency_store,
    get_rate_limiter,
)
from modelmesh.modules.api_keys.models import ApiKey
from modelmesh.modules.budgets.service import BudgetService, InMemoryBudgetStore
from modelmesh.modules.catalog.models import Model, Provider
from modelmesh.modules.gateway.idempotency import InMemoryIdempotencyStore
from modelmesh.modules.rate_limit.limiter import InMemoryTokenBucketBackend, RateLimiterService
from modelmesh.providers.mock import MockProvider
from modelmesh.providers.registry import ProviderRegistry


def _make_key(*, allowed_models: list[str] | None = None, rpm: int | None = None) -> ApiKey:
    return ApiKey(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        created_by_user_id=uuid.uuid4(),
        name="Gateway Test Key",
        key_prefix="mm_live_12345678",
        key_hash="0" * 64,
        scopes=["chat:completions", "models:read"],
        allowed_models=allowed_models,
        rate_limit_rpm_override=rpm,
        created_at=datetime.now(tz=UTC),
    )


def _mock_catalog_session(model_rows: list[tuple[Model, Provider]]) -> MagicMock:
    session = MagicMock()
    exec_result = MagicMock()
    exec_result.all.return_value = model_rows
    session.execute = AsyncMock(return_value=exec_result)
    session.add = MagicMock()
    session.flush = AsyncMock(return_value=None)
    session.commit = AsyncMock(return_value=None)
    return session


def _sample_catalog() -> list[tuple[Model, Provider]]:
    p = Provider(
        id=uuid.uuid4(),
        slug="mock",
        display_name="Mock",
        base_url="http://localhost:0/mock",
        is_enabled=True,
        is_local=True,
        config_json={},
    )
    m1 = Model(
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
    m2 = Model(
        id=uuid.uuid4(),
        provider_id=p.id,
        model_key="mock-fallback-fast",
        display_name="Mock Fast",
        context_window=32_000,
        input_cost_micro_usd_per_1k=50,
        output_cost_micro_usd_per_1k=150,
        capabilities={"chat": True},
        is_enabled=True,
    )
    return [(m1, p), (m2, p)]


@pytest.fixture
async def gw_env(
    test_app: FastAPI,
) -> AsyncIterator[tuple[AsyncClient, ApiKey, MockProvider, InMemoryBudgetStore]]:
    api_key = _make_key(allowed_models=["mock-gpt-4o-mini"], rpm=2)
    mock_provider = MockProvider(response_text="Gateway reply OK")
    registry = ProviderRegistry()
    registry.register(mock_provider)
    test_app.state.provider_registry = registry

    budget_store = InMemoryBudgetStore()
    limiter = RateLimiterService(InMemoryTokenBucketBackend(clock=lambda: 0.0))
    idem_store = InMemoryIdempotencyStore()
    session = _mock_catalog_session(_sample_catalog())

    test_app.dependency_overrides[get_authenticated_api_key] = lambda: api_key
    test_app.dependency_overrides[get_rate_limiter] = lambda: limiter
    test_app.dependency_overrides[get_idempotency_store] = lambda: idem_store
    test_app.dependency_overrides[get_gateway_budget_service] = lambda: BudgetService(budget_store)
    test_app.dependency_overrides[get_db_session] = lambda: session

    transport = ASGITransport(app=test_app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, api_key, mock_provider, budget_store


async def test_v1_models_respects_per_key_allowlist(
    gw_env: tuple[AsyncClient, ApiKey, MockProvider, InMemoryBudgetStore],
) -> None:
    client, _, _, _ = gw_env
    resp = await client.get("/v1/models")
    assert resp.status_code == 200
    ids = [item["id"] for item in resp.json()["data"]]
    assert ids == ["mock-gpt-4o-mini"]


async def test_v1_chat_completions_success_idempotency_and_headers(
    gw_env: tuple[AsyncClient, ApiKey, MockProvider, InMemoryBudgetStore],
) -> None:
    client, _, mock_provider, _ = gw_env
    body: dict[str, Any] = {
        "model": "auto",
        "messages": [{"role": "user", "content": "Hello gateway!"}],
        "max_tokens": 32,
    }
    first = await client.post(
        "/v1/chat/completions",
        headers={"Idempotency-Key": "idem-abc-123"},
        json=body,
    )
    assert first.status_code == 200
    assert first.headers["X-ModelMesh-Provider"] == "mock"
    assert first.headers["X-ModelMesh-Model"] == "mock-gpt-4o-mini"
    assert first.headers["X-ModelMesh-Fallback"] == "false"
    assert first.headers["X-ModelMesh-Attempts"] == "1"
    assert "X-RateLimit-Remaining-RPM" in first.headers
    assert first.json()["choices"][0]["message"]["content"] == "Gateway reply OK"
    assert mock_provider.call_count == 1

    # Replay returns cached response without calling provider again!
    replay = await client.post(
        "/v1/chat/completions",
        headers={"Idempotency-Key": "idem-abc-123"},
        json=body,
    )
    assert replay.status_code == 200
    assert replay.headers["X-ModelMesh-Idempotent-Replay"] == "true"
    assert replay.json()["id"] == first.json()["id"]
    assert mock_provider.call_count == 1


async def test_v1_chat_completions_blocks_disallowed_model_and_rate_limit(
    gw_env: tuple[AsyncClient, ApiKey, MockProvider, InMemoryBudgetStore],
) -> None:
    client, _, _, _ = gw_env

    denied_model = await client.post(
        "/v1/chat/completions",
        json={"model": "gpt-4o", "messages": [{"role": "user", "content": "Hi"}]},
    )
    assert denied_model.status_code == 403
    assert denied_model.json()["error"]["code"] == "model_not_permitted"

    # Exhaust RPM=2
    assert (
        await client.post(
            "/v1/chat/completions",
            json={"model": "auto", "messages": [{"role": "user", "content": "1"}]},
        )
    ).status_code == 200
    assert (
        await client.post(
            "/v1/chat/completions",
            json={"model": "auto", "messages": [{"role": "user", "content": "2"}]},
        )
    ).status_code == 200
    limited = await client.post(
        "/v1/chat/completions",
        json={"model": "auto", "messages": [{"role": "user", "content": "3"}]},
    )
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers


async def test_v1_chat_completions_sse_streaming(
    gw_env: tuple[AsyncClient, ApiKey, MockProvider, InMemoryBudgetStore],
) -> None:
    client, _, _, _ = gw_env
    resp = await client.post(
        "/v1/chat/completions",
        json={"model": "auto", "stream": True, "messages": [{"role": "user", "content": "Hi"}]},
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    assert resp.headers["cache-control"] == "no-cache"
    assert "Gateway " in resp.text
    assert "data: [DONE]" in resp.text


async def test_v1_endpoints_enforce_api_key_scopes(
    test_app: FastAPI,
    gw_env: tuple[AsyncClient, ApiKey, MockProvider, InMemoryBudgetStore],
) -> None:
    client, api_key, _, _ = gw_env
    # Read-only key cannot invoke /v1/chat/completions.
    api_key.scopes = ["models:read"]
    test_app.dependency_overrides[get_authenticated_api_key] = lambda: api_key

    assert (await client.get("/v1/models")).status_code == 200
    chat_denied = await client.post(
        "/v1/chat/completions",
        json={"model": "auto", "messages": [{"role": "user", "content": "Hi"}]},
    )
    assert chat_denied.status_code == 403
    assert chat_denied.json()["error"]["code"] == "insufficient_scope"

    # Completion-only key cannot list /v1/models.
    api_key.scopes = ["chat:completions"]
    models_denied = await client.get("/v1/models")
    assert models_denied.status_code == 403
    assert models_denied.json()["error"]["code"] == "insufficient_scope"
