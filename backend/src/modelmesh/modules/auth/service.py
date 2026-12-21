"""Authentication service: registration, login, JWT rotation, and logout."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from modelmesh.core.config import Settings
from modelmesh.core.exceptions import AuthenticationError, ConflictError, RateLimitExceededError
from modelmesh.core.security import create_token, decode_token, hash_password, verify_password
from modelmesh.modules.auth.models import User
from modelmesh.modules.auth.repository import (
    AuthRepositoryProtocol,
    LoginThrottleProtocol,
    TokenRevocationStoreProtocol,
)
from modelmesh.modules.auth.schemas import (
    CurrentUserResponse,
    LoginRequest,
    RegisterRequest,
    TokenPairResponse,
    UserMembershipSummary,
)

# Precomputed dummy Argon2id hash to reduce user-enumeration timing signals on unknown emails.
_DUMMY_PASSWORD_HASH = hash_password("modelmesh-dummy-timing-shield-not-a-password")


class AuthService:
    """Handles user identity, password verification, and JWT token lifecycle."""

    def __init__(
        self,
        repo: AuthRepositoryProtocol,
        revocation_store: TokenRevocationStoreProtocol,
        settings: Settings,
        *,
        login_throttle: LoginThrottleProtocol | None = None,
    ) -> None:
        self._repo = repo
        self._revocation = revocation_store
        self._settings = settings
        self._throttle = login_throttle

    def _issue_token_pair(self, user_id: uuid.UUID) -> TokenPairResponse:
        secret = self._settings.jwt_secret_key.get_secret_value()
        alg = self._settings.jwt_algorithm
        access_delta = timedelta(minutes=self._settings.jwt_access_token_expire_minutes)
        refresh_delta = timedelta(days=self._settings.jwt_refresh_token_expire_days)

        access_token, _ = create_token(
            user_id=user_id,
            token_type="access",  # noqa: S106
            secret_key=secret,
            algorithm=alg,
            expires_delta=access_delta,
        )
        refresh_token, _ = create_token(
            user_id=user_id,
            token_type="refresh",  # noqa: S106
            secret_key=secret,
            algorithm=alg,
            expires_delta=refresh_delta,
        )
        return TokenPairResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in_seconds=int(access_delta.total_seconds()),
        )

    async def register(self, payload: RegisterRequest) -> User:
        existing = await self._repo.get_user_by_email(payload.email)
        if existing is not None:
            raise ConflictError("An account with this email already exists.")
        password_hash = hash_password(payload.password)
        return await self._repo.create_user(
            email=payload.email,
            full_name=payload.full_name,
            password_hash=password_hash,
        )

    async def login(self, payload: LoginRequest) -> TokenPairResponse:
        if self._throttle is not None and await self._throttle.is_blocked(payload.email):
            raise RateLimitExceededError(
                "Too many failed login attempts. Please try again later.",
                code="login_throttled",
                retry_after_seconds=300,
            )

        user = await self._repo.get_user_by_email(payload.email)
        if user is None:
            verify_password(payload.password, _DUMMY_PASSWORD_HASH)
            if self._throttle is not None:
                await self._throttle.record_failure(payload.email)
            raise AuthenticationError("Invalid email or password.")

        if not verify_password(payload.password, user.password_hash):
            if self._throttle is not None:
                await self._throttle.record_failure(payload.email)
            raise AuthenticationError("Invalid email or password.")

        if not user.is_active:
            raise AuthenticationError("This account is disabled.", code="account_disabled")

        if self._throttle is not None:
            await self._throttle.clear(payload.email)
        return self._issue_token_pair(user.id)

    async def refresh(self, refresh_token: str) -> TokenPairResponse:
        claims = decode_token(
            refresh_token,
            expected_type="refresh",
            secret_key=self._settings.jwt_secret_key.get_secret_value(),
            algorithm=self._settings.jwt_algorithm,
        )
        if await self._revocation.is_revoked(claims.jti):
            raise AuthenticationError("Refresh token has been revoked.", code="token_revoked")

        user = await self._repo.get_user_by_id(claims.user_id)
        if user is None or not user.is_active:
            raise AuthenticationError("User account is not available.")

        remaining_ttl = int((claims.expires_at - datetime.now(tz=UTC)).total_seconds())
        await self._revocation.revoke(claims.jti, ttl_seconds=max(1, remaining_ttl))
        return self._issue_token_pair(user.id)

    async def logout(self, refresh_token: str) -> None:
        claims = decode_token(
            refresh_token,
            expected_type="refresh",
            secret_key=self._settings.jwt_secret_key.get_secret_value(),
            algorithm=self._settings.jwt_algorithm,
        )
        remaining_ttl = int((claims.expires_at - datetime.now(tz=UTC)).total_seconds())
        if remaining_ttl > 0:
            await self._revocation.revoke(claims.jti, ttl_seconds=remaining_ttl)

    async def resolve_access_user(self, access_token: str) -> User:
        claims = decode_token(
            access_token,
            expected_type="access",
            secret_key=self._settings.jwt_secret_key.get_secret_value(),
            algorithm=self._settings.jwt_algorithm,
        )
        user = await self._repo.get_user_by_id(claims.user_id)
        if user is None or not user.is_active:
            raise AuthenticationError("User account is not available.")
        return user

    async def get_current_user_profile(self, user: User) -> CurrentUserResponse:
        rows = await self._repo.list_memberships_with_org(user.id)
        memberships = [
            UserMembershipSummary(
                organization_id=org.id,
                organization_name=org.name,
                organization_slug=org.slug,
                role=membership.role,
            )
            for membership, org in rows
        ]
        return CurrentUserResponse(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            is_active=user.is_active,
            is_platform_admin=user.is_platform_admin,
            created_at=user.created_at,
            memberships=memberships,
        )
