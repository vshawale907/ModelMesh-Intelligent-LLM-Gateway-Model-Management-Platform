"""Repository and token revocation store for user authentication."""

from __future__ import annotations

import uuid
from typing import Protocol

from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from modelmesh.modules.auth.models import User
from modelmesh.modules.organizations.models import Organization, OrgMembership
from modelmesh.redis.client import RedisKeyBuilder


class AuthRepositoryProtocol(Protocol):
    async def get_user_by_id(self, user_id: uuid.UUID) -> User | None: ...

    async def get_user_by_email(self, email: str) -> User | None: ...

    async def create_user(
        self,
        *,
        email: str,
        full_name: str,
        password_hash: str,
    ) -> User: ...

    async def list_memberships_with_org(
        self,
        user_id: uuid.UUID,
    ) -> list[tuple[OrgMembership, Organization]]: ...


class TokenRevocationStoreProtocol(Protocol):
    async def revoke(self, jti: str, *, ttl_seconds: int) -> None: ...

    async def is_revoked(self, jti: str) -> bool: ...


class LoginThrottleProtocol(Protocol):
    async def is_blocked(self, identifier: str) -> bool: ...

    async def record_failure(self, identifier: str) -> None: ...

    async def clear(self, identifier: str) -> None: ...


class SqlAlchemyAuthRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_user_by_id(self, user_id: uuid.UUID) -> User | None:
        return await self._session.get(User, user_id)

    async def get_user_by_email(self, email: str) -> User | None:
        return (await self._session.scalars(select(User).where(User.email == email))).first()

    async def create_user(
        self,
        *,
        email: str,
        full_name: str,
        password_hash: str,
    ) -> User:
        user = User(
            email=email,
            full_name=full_name,
            password_hash=password_hash,
            is_active=True,
            is_platform_admin=False,  # Never assignable through self-registration.
        )
        self._session.add(user)
        await self._session.flush()
        return user

    async def list_memberships_with_org(
        self,
        user_id: uuid.UUID,
    ) -> list[tuple[OrgMembership, Organization]]:
        stmt = (
            select(OrgMembership, Organization)
            .join(Organization, Organization.id == OrgMembership.organization_id)
            .where(OrgMembership.user_id == user_id)
            .order_by(Organization.created_at.asc())
        )
        rows = (await self._session.execute(stmt)).all()
        return [(row[0], row[1]) for row in rows]


class RedisTokenRevocationStore:
    """Stores revoked refresh-token JTIs in Redis until natural expiry."""

    def __init__(self, redis: Redis, key_builder: RedisKeyBuilder) -> None:
        self._redis = redis
        self._keys = key_builder

    async def revoke(self, jti: str, *, ttl_seconds: int) -> None:
        if ttl_seconds <= 0:
            return
        await self._redis.set(self._keys.build("auth", "revoked_jti", jti), "1", ex=ttl_seconds)

    async def is_revoked(self, jti: str) -> bool:
        return bool(await self._redis.exists(self._keys.build("auth", "revoked_jti", jti)))


class RedisLoginThrottle:
    """Simple fixed-window Redis counter throttling repeated failed logins."""

    def __init__(
        self,
        redis: Redis,
        key_builder: RedisKeyBuilder,
        *,
        max_attempts: int = 5,
        window_seconds: int = 300,
    ) -> None:
        self._redis = redis
        self._keys = key_builder
        self._max_attempts = max_attempts
        self._window_seconds = window_seconds

    async def is_blocked(self, identifier: str) -> bool:
        raw = await self._redis.get(self._keys.build("auth", "login_fail", identifier))
        return int(raw) >= self._max_attempts if raw is not None else False

    async def record_failure(self, identifier: str) -> None:
        key = self._keys.build("auth", "login_fail", identifier)
        count = await self._redis.incr(key)
        if int(count) == 1:
            await self._redis.expire(key, self._window_seconds)

    async def clear(self, identifier: str) -> None:
        await self._redis.delete(self._keys.build("auth", "login_fail", identifier))
