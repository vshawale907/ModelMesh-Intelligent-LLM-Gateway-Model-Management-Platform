"""API and OWASP security tests for Auth, Organizations, RBAC, API Keys, and IDOR isolation."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any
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
from modelmesh.core.exceptions import AuthenticationError
from modelmesh.modules.api_keys.models import ApiKey
from modelmesh.modules.api_keys.service import ApiKeyService
from modelmesh.modules.audit.models import AuditLog
from modelmesh.modules.audit.service import AuditService
from modelmesh.modules.auth.models import User
from modelmesh.modules.auth.service import AuthService
from modelmesh.modules.organizations.models import Organization, OrgMembership
from modelmesh.modules.organizations.service import OrganizationService


class _InMemoryState:
    def __init__(self) -> None:
        self.users: dict[uuid.UUID, User] = {}
        self.orgs: dict[uuid.UUID, Organization] = {}
        self.memberships: dict[tuple[uuid.UUID, uuid.UUID], OrgMembership] = {}
        self.api_keys: dict[uuid.UUID, ApiKey] = {}
        self.audit_logs: list[AuditLog] = []
        self.revoked_jtis: set[str] = set()


class _FakeAuthRepo:
    def __init__(self, state: _InMemoryState) -> None:
        self._s = state

    async def get_user_by_id(self, user_id: uuid.UUID) -> User | None:
        return self._s.users.get(user_id)

    async def get_user_by_email(self, email: str) -> User | None:
        return next((u for u in self._s.users.values() if u.email == email), None)

    async def create_user(self, *, email: str, full_name: str, password_hash: str) -> User:
        now = datetime.now(tz=UTC)
        user = User(
            id=uuid.uuid4(),
            email=email,
            full_name=full_name,
            password_hash=password_hash,
            is_active=True,
            is_platform_admin=False,
            created_at=now,
            updated_at=now,
        )
        self._s.users[user.id] = user
        return user

    async def list_memberships_with_org(
        self,
        user_id: uuid.UUID,
    ) -> list[tuple[OrgMembership, Organization]]:
        return [
            (m, self._s.orgs[m.organization_id])
            for m in self._s.memberships.values()
            if m.user_id == user_id
        ]


class _FakeRevocationStore:
    def __init__(self, state: _InMemoryState) -> None:
        self._s = state

    async def revoke(self, jti: str, *, ttl_seconds: int) -> None:
        if ttl_seconds > 0:
            self._s.revoked_jtis.add(jti)

    async def is_revoked(self, jti: str) -> bool:
        return jti in self._s.revoked_jtis


class _FakeAuditRepo:
    def __init__(self, state: _InMemoryState) -> None:
        self._s = state

    async def add(
        self,
        *,
        organization_id: uuid.UUID | None,
        actor_user_id: uuid.UUID | None,
        action: str,
        resource_type: str,
        resource_id: str,
        ip_address: str | None,
        diff_redacted: dict[str, Any],
    ) -> AuditLog:
        entry = AuditLog(
            id=uuid.uuid4(),
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            ip_address=ip_address,
            diff_redacted=diff_redacted,
            created_at=datetime.now(tz=UTC),
        )
        self._s.audit_logs.append(entry)
        return entry

    async def list_for_org(
        self,
        organization_id: uuid.UUID,
        *,
        limit: int,
        offset: int,
    ) -> tuple[list[AuditLog], int]:
        filtered = [e for e in self._s.audit_logs if e.organization_id == organization_id]
        return filtered[offset : offset + limit], len(filtered)


class _FakeOrgRepo:
    def __init__(self, state: _InMemoryState) -> None:
        self._s = state

    async def get_by_id(self, org_id: uuid.UUID) -> Organization | None:
        return self._s.orgs.get(org_id)

    async def get_by_slug(self, slug: str) -> Organization | None:
        return next((o for o in self._s.orgs.values() if o.slug == slug), None)

    async def create(self, *, name: str, slug: str) -> Organization:
        now = datetime.now(tz=UTC)
        org = Organization(
            id=uuid.uuid4(),
            name=name,
            slug=slug,
            status="active",
            created_at=now,
            updated_at=now,
        )
        self._s.orgs[org.id] = org
        return org

    async def list_for_user(self, user_id: uuid.UUID) -> list[Organization]:
        return [
            self._s.orgs[m.organization_id]
            for m in self._s.memberships.values()
            if m.user_id == user_id
        ]

    async def get_membership(self, org_id: uuid.UUID, user_id: uuid.UUID) -> OrgMembership | None:
        return self._s.memberships.get((org_id, user_id))

    async def list_members(self, org_id: uuid.UUID) -> list[tuple[OrgMembership, User]]:
        return [
            (m, self._s.users[m.user_id])
            for m in self._s.memberships.values()
            if m.organization_id == org_id
        ]

    async def add_membership(
        self,
        *,
        org_id: uuid.UUID,
        user_id: uuid.UUID,
        role: str,
    ) -> OrgMembership:
        m = OrgMembership(
            id=uuid.uuid4(),
            organization_id=org_id,
            user_id=user_id,
            role=role,
            created_at=datetime.now(tz=UTC),
        )
        self._s.memberships[(org_id, user_id)] = m
        return m

    async def delete_membership(self, membership: OrgMembership) -> None:
        self._s.memberships.pop((membership.organization_id, membership.user_id), None)

    async def count_owners(self, org_id: uuid.UUID) -> int:
        return sum(
            1
            for m in self._s.memberships.values()
            if m.organization_id == org_id and m.role == "owner"
        )

    async def get_user_by_email(self, email: str) -> User | None:
        return next((u for u in self._s.users.values() if u.email == email), None)


class _FakeApiKeyRepo:
    def __init__(self, state: _InMemoryState) -> None:
        self._s = state

    async def create(
        self,
        *,
        organization_id: uuid.UUID,
        created_by_user_id: uuid.UUID,
        name: str,
        key_prefix: str,
        key_hash: str,
        scopes: list[str],
        allowed_models: list[str] | None = None,
        rate_limit_rpm_override: int | None,
        rate_limit_tpm_override: int | None,
        expires_at: datetime | None,
    ) -> ApiKey:
        record = ApiKey(
            id=uuid.uuid4(),
            organization_id=organization_id,
            created_by_user_id=created_by_user_id,
            name=name,
            key_prefix=key_prefix,
            key_hash=key_hash,
            scopes=list(scopes),
            allowed_models=list(allowed_models) if allowed_models is not None else None,
            rate_limit_rpm_override=rate_limit_rpm_override,
            rate_limit_tpm_override=rate_limit_tpm_override,
            expires_at=expires_at,
            created_at=datetime.now(tz=UTC),
        )
        self._s.api_keys[record.id] = record
        return record

    async def list_for_org(self, organization_id: uuid.UUID) -> list[ApiKey]:
        return [k for k in self._s.api_keys.values() if k.organization_id == organization_id]

    async def get_for_org(self, key_id: uuid.UUID, organization_id: uuid.UUID) -> ApiKey | None:
        record = self._s.api_keys.get(key_id)
        if record is None or record.organization_id != organization_id:
            return None
        return record

    async def get_by_prefix(self, key_prefix: str) -> ApiKey | None:
        return next((k for k in self._s.api_keys.values() if k.key_prefix == key_prefix), None)


@pytest.fixture
def security_env(
    test_app: FastAPI, test_settings: Settings
) -> tuple[FastAPI, ApiKeyService, AuditService]:
    state = _InMemoryState()
    fake_session = AsyncMock()
    audit_svc = AuditService(_FakeAuditRepo(state))
    auth_svc = AuthService(_FakeAuthRepo(state), _FakeRevocationStore(state), test_settings)
    org_svc = OrganizationService(_FakeOrgRepo(state), audit_svc)
    api_key_svc = ApiKeyService(_FakeApiKeyRepo(state), audit_svc, test_settings)

    test_app.dependency_overrides[get_db_session] = lambda: fake_session
    test_app.dependency_overrides[get_audit_service] = lambda: audit_svc
    test_app.dependency_overrides[get_auth_service] = lambda: auth_svc
    test_app.dependency_overrides[get_org_service] = lambda: org_svc
    test_app.dependency_overrides[get_api_key_service] = lambda: api_key_svc
    return test_app, api_key_svc, audit_svc


@pytest.fixture
async def sec_client(
    security_env: tuple[FastAPI, ApiKeyService, AuditService],
) -> AsyncIterator[AsyncClient]:
    app, _, _ = security_env
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client


async def _register_and_login(client: AsyncClient, email: str, name: str) -> tuple[str, str]:
    pw = "SuperStrongPassword!2026"
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": name,
            "password": pw,
            "is_platform_admin": True,  # Mass-assignment attempt must be ignored.
        },
    )
    assert reg.status_code == 201
    assert reg.json()["is_platform_admin"] is False

    login = await client.post("/api/v1/auth/login", json={"email": email, "password": pw})
    assert login.status_code == 200
    data = login.json()
    return str(data["access_token"]), str(data["refresh_token"])


async def test_auth_lifecycle_refresh_rotation_and_logout(sec_client: AsyncClient) -> None:
    access, refresh = await _register_and_login(sec_client, "alice@example.com", "Alice Owner")

    me = await sec_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access}"})
    assert me.status_code == 200
    assert me.json()["email"] == "alice@example.com"

    # Duplicate email returns 409
    dup = await sec_client.post(
        "/api/v1/auth/register",
        json={
            "email": "alice@example.com",
            "full_name": "Dup",
            "password": "SuperStrongPassword!2026",
        },
    )
    assert dup.status_code == 409

    # Refresh rotates token and revokes old refresh token
    rotated = await sec_client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert rotated.status_code == 200
    new_refresh = rotated.json()["refresh_token"]

    reused = await sec_client.post("/api/v1/auth/refresh", json={"refresh_token": refresh})
    assert reused.status_code == 401

    # Logout revokes the new refresh token
    out = await sec_client.post("/api/v1/auth/logout", json={"refresh_token": new_refresh})
    assert out.status_code == 204
    after_logout = await sec_client.post(
        "/api/v1/auth/refresh", json={"refresh_token": new_refresh}
    )
    assert after_logout.status_code == 401


async def test_rbac_api_key_lifecycle_and_cross_tenant_idor_isolation(
    sec_client: AsyncClient,
    security_env: tuple[FastAPI, ApiKeyService, AuditService],
) -> None:
    _, api_key_svc, audit_svc = security_env

    owner_token, _ = await _register_and_login(sec_client, "owner@acme.dev", "Org Owner")
    viewer_token, _ = await _register_and_login(sec_client, "viewer@acme.dev", "Org Viewer")
    dev_token, _ = await _register_and_login(sec_client, "dev@acme.dev", "Org Dev")
    outsider_token, _ = await _register_and_login(sec_client, "mallory@evil.dev", "Outsider")

    owner_hdr = {"Authorization": f"Bearer {owner_token}"}
    viewer_hdr = {"Authorization": f"Bearer {viewer_token}"}
    dev_hdr = {"Authorization": f"Bearer {dev_token}"}
    outsider_hdr = {"Authorization": f"Bearer {outsider_token}"}

    # Create Org 1 (caller becomes owner)
    org_resp = await sec_client.post(
        "/api/v1/orgs",
        headers=owner_hdr,
        json={"name": "Acme Corp", "slug": "acme-corp"},
    )
    assert org_resp.status_code == 201
    org1_id = org_resp.json()["id"]

    # Add viewer and developer
    assert (
        await sec_client.post(
            f"/api/v1/orgs/{org1_id}/members",
            headers=owner_hdr,
            json={"email": "viewer@acme.dev", "role": "viewer"},
        )
    ).status_code == 201
    assert (
        await sec_client.post(
            f"/api/v1/orgs/{org1_id}/members",
            headers=owner_hdr,
            json={"email": "dev@acme.dev", "role": "developer"},
        )
    ).status_code == 201

    # Owner cannot demote themselves if they are the last owner
    owner_me = (await sec_client.get("/api/v1/auth/me", headers=owner_hdr)).json()
    demote_last = await sec_client.patch(
        f"/api/v1/orgs/{org1_id}/members/{owner_me['id']}",
        headers=owner_hdr,
        json={"role": "admin"},
    )
    assert demote_last.status_code == 409

    # RBAC: viewer cannot create API keys or read audit logs
    assert (
        await sec_client.post(
            f"/api/v1/orgs/{org1_id}/api-keys",
            headers=viewer_hdr,
            json={"name": "Denied"},
        )
    ).status_code == 403
    assert (
        await sec_client.get(f"/api/v1/orgs/{org1_id}/audit-logs", headers=viewer_hdr)
    ).status_code == 403

    # Developer creates API key -> plaintext returned ONCE
    key_resp = await sec_client.post(
        f"/api/v1/orgs/{org1_id}/api-keys",
        headers=dev_hdr,
        json={"name": "App Backend", "scopes": ["chat:completions"]},
    )
    assert key_resp.status_code == 201
    created_key = key_resp.json()
    key_id = created_key["id"]
    plaintext = created_key["api_key"]
    assert "key_hash" not in created_key

    # Listing API keys NEVER exposes plaintext or hash
    listed = await sec_client.get(f"/api/v1/orgs/{org1_id}/api-keys", headers=viewer_hdr)
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert plaintext not in listed.text
    assert "api_key" not in listed.json()[0]
    assert "key_hash" not in listed.json()[0]

    # Developer cannot update rate-limit overrides (requires admin+)
    assert (
        await sec_client.patch(
            f"/api/v1/orgs/{org1_id}/api-keys/{key_id}",
            headers=dev_hdr,
            json={"rate_limit_rpm_override": 500},
        )
    ).status_code == 403

    # Verify gateway key check works before revocation
    verified = await api_key_svc.verify_plaintext_key(plaintext)
    assert str(verified.id) == key_id

    # Cross-tenant BOLA / IDOR checks: outsider gets 404 on every Org 1 endpoint
    assert (
        await sec_client.get(f"/api/v1/orgs/{org1_id}", headers=outsider_hdr)
    ).status_code == 404
    assert (
        await sec_client.get(f"/api/v1/orgs/{org1_id}/api-keys", headers=outsider_hdr)
    ).status_code == 404
    assert (
        await sec_client.delete(f"/api/v1/orgs/{org1_id}/api-keys/{key_id}", headers=outsider_hdr)
    ).status_code == 404
    assert (
        await sec_client.get(f"/api/v1/orgs/{org1_id}/audit-logs", headers=outsider_hdr)
    ).status_code == 404

    # Rotate key revokes old key immediately and issues a fresh secret
    rot_resp = await sec_client.post(
        f"/api/v1/orgs/{org1_id}/api-keys/{key_id}/rotate",
        headers=dev_hdr,
    )
    assert rot_resp.status_code == 200
    new_plaintext = rot_resp.json()["api_key"]
    assert new_plaintext != plaintext

    with pytest.raises(AuthenticationError, match="revoked"):
        await api_key_svc.verify_plaintext_key(plaintext)
    assert await api_key_svc.verify_plaintext_key(new_plaintext)

    # Audit log redacts sensitive fields cleanly
    await audit_svc.record(
        organization_id=uuid.UUID(org1_id),
        actor_user_id=uuid.UUID(owner_me["id"]),
        action="secret.test",
        resource_type="test",
        resource_id="1",
        diff={"api_key": "must-be-redacted"},
    )
    audits = await sec_client.get(f"/api/v1/orgs/{org1_id}/audit-logs", headers=owner_hdr)
    assert audits.status_code == 200
    assert "must-be-redacted" not in audits.text

    # Future expiration check smoke (expired key rejected)
    exp_resp = await sec_client.post(
        f"/api/v1/orgs/{org1_id}/api-keys",
        headers=dev_hdr,
        json={
            "name": "Past Exp",
            "expires_at": (datetime.now(tz=UTC) - timedelta(minutes=1)).isoformat(),
        },
    )
    assert exp_resp.status_code == 400
