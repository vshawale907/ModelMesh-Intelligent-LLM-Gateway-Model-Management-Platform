"""Comprehensive OWASP API security test suite for Phase 4 authentication & isolation."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from modelmesh.api.deps import (
    get_api_key_service,
    get_audit_service,
    get_auth_service,
    get_db_session,
    get_org_service,
)
from modelmesh.core.config import Settings
from modelmesh.core.exceptions import (
    AuthenticationError,
    AuthorizationError,
    RateLimitExceededError,
)
from modelmesh.core.security import create_token
from modelmesh.modules.api_keys.service import ApiKeyService
from modelmesh.modules.audit.service import AuditService
from modelmesh.modules.auth.schemas import LoginRequest
from modelmesh.modules.auth.service import AuthService
from modelmesh.modules.organizations.service import OrganizationService
from tests.security.test_auth_rbac_idor import (
    _FakeApiKeyRepo,
    _FakeAuditRepo,
    _FakeAuthRepo,
    _FakeOrgRepo,
    _FakeRevocationStore,
    _InMemoryState,
)


class _InMemoryLoginThrottle:
    def __init__(self, max_attempts: int = 3) -> None:
        self._max = max_attempts
        self._counts: dict[str, int] = {}

    async def is_blocked(self, identifier: str) -> bool:
        return self._counts.get(identifier, 0) >= self._max

    async def record_failure(self, identifier: str) -> None:
        self._counts[identifier] = self._counts.get(identifier, 0) + 1

    async def clear(self, identifier: str) -> None:
        self._counts.pop(identifier, None)


@pytest.fixture
def phase4_env(
    test_app: FastAPI,
    test_settings: Settings,
) -> tuple[FastAPI, AuthService, ApiKeyService]:
    state = _InMemoryState()
    fake_session = AsyncMock()
    audit_svc = AuditService(_FakeAuditRepo(state))
    auth_svc = AuthService(
        _FakeAuthRepo(state),
        _FakeRevocationStore(state),
        test_settings,
        login_throttle=_InMemoryLoginThrottle(max_attempts=3),
    )
    org_svc = OrganizationService(_FakeOrgRepo(state), audit_svc)
    api_key_svc = ApiKeyService(_FakeApiKeyRepo(state), audit_svc, test_settings)

    test_app.dependency_overrides[get_db_session] = lambda: fake_session
    test_app.dependency_overrides[get_audit_service] = lambda: audit_svc
    test_app.dependency_overrides[get_auth_service] = lambda: auth_svc
    test_app.dependency_overrides[get_org_service] = lambda: org_svc
    test_app.dependency_overrides[get_api_key_service] = lambda: api_key_svc
    return test_app, auth_svc, api_key_svc


@pytest.fixture
async def p4_client(
    phase4_env: tuple[FastAPI, AuthService, ApiKeyService],
) -> AsyncIterator[AsyncClient]:
    app, _, _ = phase4_env
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="https://testserver") as client:
        yield client


async def test_unauthorized_requests_and_hsts_over_https(
    p4_client: AsyncClient,
    test_settings: Settings,
) -> None:
    missing = await p4_client.get("/api/v1/auth/me")
    assert missing.status_code == 401
    assert "max-age=" in missing.headers["Strict-Transport-Security"]

    bad_scheme = await p4_client.get("/api/v1/auth/me", headers={"Authorization": "Basic abc"})
    assert bad_scheme.status_code == 401

    garbage = await p4_client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not.a.jwt"})
    assert garbage.status_code == 401

    # Refresh token must NOT be accepted as an access token
    refresh_jwt, _ = create_token(
        user_id=uuid.uuid4(),
        token_type="refresh",
        secret_key=test_settings.jwt_secret_key.get_secret_value(),
        algorithm=test_settings.jwt_algorithm,
        expires_delta=timedelta(minutes=5),
    )
    wrong_typ = await p4_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {refresh_jwt}"},
    )
    assert wrong_typ.status_code == 401


async def test_weak_password_policy_and_login_bruteforce_throttling(
    p4_client: AsyncClient,
    phase4_env: tuple[FastAPI, AuthService, ApiKeyService],
) -> None:
    _, auth_svc, _ = phase4_env

    for weak in ("password1234", "onlylettersonly", "aaaaaaaaaaaa"):
        resp = await p4_client.post(
            "/api/v1/auth/register",
            json={"email": "weak@example.com", "full_name": "Weak User", "password": weak},
        )
        assert resp.status_code == 422

    # Valid registration
    reg = await p4_client.post(
        "/api/v1/auth/register",
        json={
            "email": "target@example.com",
            "full_name": "Target User",
            "password": "StrongPassword!2026",
        },
    )
    assert reg.status_code == 201

    # Three failed attempts trigger throttling (429)
    for _ in range(3):
        with pytest.raises(AuthenticationError):
            await auth_svc.login(LoginRequest(email="target@example.com", password="wrong"))

    with pytest.raises(RateLimitExceededError) as exc_info:
        await auth_svc.login(
            LoginRequest(email="target@example.com", password="StrongPassword!2026")
        )
    assert exc_info.value.retry_after_seconds == 300


async def test_api_key_invalid_revoked_expired_and_model_permissions(
    p4_client: AsyncClient,
    phase4_env: tuple[FastAPI, AuthService, ApiKeyService],
) -> None:
    _, _, api_key_svc = phase4_env

    reg = await p4_client.post(
        "/api/v1/auth/register",
        json={
            "email": "owner@org.dev",
            "full_name": "Key Owner",
            "password": "StrongPassword!2026",
        },
    )
    assert reg.status_code == 201
    login = await p4_client.post(
        "/api/v1/auth/login",
        json={"email": "owner@org.dev", "password": "StrongPassword!2026"},
    )
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    org_id = (
        await p4_client.post("/api/v1/orgs", headers=headers, json={"name": "Org", "slug": "org"})
    ).json()["id"]

    # Reject empty allowed_models list
    bad_models = await p4_client.post(
        f"/api/v1/orgs/{org_id}/api-keys",
        headers=headers,
        json={"name": "Bad Key", "allowed_models": []},
    )
    assert bad_models.status_code == 422

    # Create key restricted to specific model(s)
    created = await p4_client.post(
        f"/api/v1/orgs/{org_id}/api-keys",
        headers=headers,
        json={
            "name": "Scoped Key",
            "allowed_models": ["gpt-4o-mini", "gemini-2.0-flash"],
        },
    )
    assert created.status_code == 201
    key_id = created.json()["id"]
    plaintext = created.json()["api_key"]
    assert created.json()["allowed_models"] == ["gemini-2.0-flash", "gpt-4o-mini"]

    # Verify allowed vs disallowed model enforcement
    record = await api_key_svc.verify_plaintext_key(plaintext)
    api_key_svc.assert_model_allowed(record, "gpt-4o-mini")
    with pytest.raises(AuthorizationError) as denied:
        api_key_svc.assert_model_allowed(record, "gpt-4o")
    assert denied.value.code == "model_not_permitted"

    # Rotation preserves allowed_models
    rotated = await p4_client.post(
        f"/api/v1/orgs/{org_id}/api-keys/{key_id}/rotate",
        headers=headers,
    )
    assert rotated.status_code == 200
    new_key = rotated.json()["api_key"]
    assert rotated.json()["allowed_models"] == ["gemini-2.0-flash", "gpt-4o-mini"]

    # Invalid / tampered keys fail safely
    with pytest.raises(AuthenticationError):
        await api_key_svc.verify_plaintext_key("not-even-a-key")
    with pytest.raises(AuthenticationError):
        await api_key_svc.verify_plaintext_key(new_key[:-2] + "ff")

    # Old rotated key is revoked
    with pytest.raises(AuthenticationError, match="revoked"):
        await api_key_svc.verify_plaintext_key(plaintext)

    # Expired key rejected
    new_record = await api_key_svc.verify_plaintext_key(new_key)
    new_record.expires_at = datetime.now(tz=UTC) - timedelta(seconds=5)
    with pytest.raises(AuthenticationError, match="expired"):
        await api_key_svc.verify_plaintext_key(new_key)


async def test_cross_user_and_cross_org_isolation_prevents_idor(p4_client: AsyncClient) -> None:
    async def _setup_user(email: str, slug: str) -> tuple[dict[str, str], str]:
        await p4_client.post(
            "/api/v1/auth/register",
            json={"email": email, "full_name": email, "password": "StrongPassword!2026"},
        )
        tok = (
            await p4_client.post(
                "/api/v1/auth/login",
                json={"email": email, "password": "StrongPassword!2026"},
            )
        ).json()["access_token"]
        hdr = {"Authorization": f"Bearer {tok}"}
        oid = (
            await p4_client.post("/api/v1/orgs", headers=hdr, json={"name": slug, "slug": slug})
        ).json()["id"]
        return hdr, str(oid)

    hdr_a, org_a = await _setup_user("alice@org-a.dev", "org-alpha")
    hdr_b, org_b = await _setup_user("bob@org-b.dev", "org-beta")

    key_a = (
        await p4_client.post(
            f"/api/v1/orgs/{org_a}/api-keys",
            headers=hdr_a,
            json={"name": "Alpha Secret"},
        )
    ).json()["id"]

    # Bob cannot read/modify/delete Alice's org, members, API keys, or audit logs
    assert (await p4_client.get(f"/api/v1/orgs/{org_a}", headers=hdr_b)).status_code == 404
    assert (
        await p4_client.patch(
            f"/api/v1/orgs/{org_a}",
            headers=hdr_b,
            json={"name": "Hijacked"},
        )
    ).status_code == 404
    assert (await p4_client.get(f"/api/v1/orgs/{org_a}/members", headers=hdr_b)).status_code == 404
    assert (
        await p4_client.post(
            f"/api/v1/orgs/{org_a}/members",
            headers=hdr_b,
            json={"email": "bob@org-b.dev", "role": "owner"},
        )
    ).status_code == 404
    assert (
        await p4_client.patch(
            f"/api/v1/orgs/{org_a}/api-keys/{key_a}",
            headers=hdr_b,
            json={"name": "Tampered"},
        )
    ).status_code == 404
    assert (
        await p4_client.post(
            f"/api/v1/orgs/{org_a}/api-keys/{key_a}/rotate",
            headers=hdr_b,
        )
    ).status_code == 404
    assert (
        await p4_client.delete(
            f"/api/v1/orgs/{org_a}/api-keys/{key_a}",
            headers=hdr_b,
        )
    ).status_code == 404
    assert (
        await p4_client.get(f"/api/v1/orgs/{org_a}/audit-logs", headers=hdr_b)
    ).status_code == 404

    # Alice still sees only her org
    alice_orgs = (await p4_client.get("/api/v1/orgs", headers=hdr_a)).json()
    assert [o["id"] for o in alice_orgs] == [org_a]
    assert org_b not in str(alice_orgs)
