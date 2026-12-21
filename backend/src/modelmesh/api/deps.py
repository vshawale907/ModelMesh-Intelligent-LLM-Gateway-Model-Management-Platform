"""FastAPI dependency injection providers."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated, cast

from fastapi import Depends, Header, Request
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from modelmesh.core.config import Settings
from modelmesh.core.exceptions import AuthenticationError
from modelmesh.db.session import DatabaseManager
from modelmesh.modules.api_keys.repository import SqlAlchemyApiKeyRepository
from modelmesh.modules.api_keys.service import ApiKeyService
from modelmesh.modules.audit.repository import SqlAlchemyAuditRepository
from modelmesh.modules.audit.service import AuditService
from modelmesh.modules.auth.models import User
from modelmesh.modules.auth.repository import (
    RedisLoginThrottle,
    RedisTokenRevocationStore,
    SqlAlchemyAuthRepository,
)
from modelmesh.modules.auth.service import AuthService
from modelmesh.modules.organizations.repository import SqlAlchemyOrganizationRepository
from modelmesh.modules.organizations.service import OrganizationService
from modelmesh.redis.client import RedisManager


def get_app_settings(request: Request) -> Settings:
    """Resolve the active Settings instance stored on app state."""
    return cast(Settings, request.app.state.settings)


def get_db_manager(request: Request) -> DatabaseManager:
    """Resolve the shared DatabaseManager from app state."""
    return cast(DatabaseManager, request.app.state.db_manager)


def get_redis_manager(request: Request) -> RedisManager:
    """Resolve the shared RedisManager from app state."""
    return cast(RedisManager, request.app.state.redis_manager)


async def get_db_session(
    db_manager: Annotated[DatabaseManager, Depends(get_db_manager)],
) -> AsyncIterator[AsyncSession]:
    """Yield a scoped async SQLAlchemy session for the current request."""
    async for session in db_manager.session():
        yield session


def get_redis(
    redis_manager: Annotated[RedisManager, Depends(get_redis_manager)],
) -> Redis:
    """Return the shared async Redis client."""
    return redis_manager.client


def get_audit_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> AuditService:
    """Resolve the AuditService bound to the current request DB session."""
    return AuditService(SqlAlchemyAuditRepository(session))


def get_auth_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    redis_manager: Annotated[RedisManager, Depends(get_redis_manager)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> AuthService:
    """Resolve the AuthService with SQLAlchemy repo and Redis revocation store."""
    return AuthService(
        repo=SqlAlchemyAuthRepository(session),
        revocation_store=RedisTokenRevocationStore(redis_manager.client, redis_manager.keys),
        settings=settings,
        login_throttle=RedisLoginThrottle(redis_manager.client, redis_manager.keys),
    )


def get_org_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    audit_service: Annotated[AuditService, Depends(get_audit_service)],
) -> OrganizationService:
    """Resolve the OrganizationService bound to the current request DB session."""
    return OrganizationService(SqlAlchemyOrganizationRepository(session), audit_service)


def get_api_key_service(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    audit_service: Annotated[AuditService, Depends(get_audit_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> ApiKeyService:
    """Resolve the ApiKeyService bound to the current request DB session."""
    return ApiKeyService(SqlAlchemyApiKeyRepository(session), audit_service, settings)


def extract_bearer_token(
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
) -> str:
    """Extract a Bearer credential from the Authorization header."""
    if not authorization:
        raise AuthenticationError("Missing Authorization header.")
    parts = authorization.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise AuthenticationError("Authorization header must use Bearer scheme.")
    return parts[1].strip()


async def get_current_user(
    token: Annotated[str, Depends(extract_bearer_token)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> User:
    """Resolve and validate the authenticated user from a Bearer JWT access token."""
    return await auth_service.resolve_access_user(token)


def get_client_ip(request: Request) -> str | None:
    """Return the immediate client IP address for audit records."""
    return request.client.host if request.client is not None else None


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
DbManagerDep = Annotated[DatabaseManager, Depends(get_db_manager)]
RedisManagerDep = Annotated[RedisManager, Depends(get_redis_manager)]
DbSessionDep = Annotated[AsyncSession, Depends(get_db_session)]
RedisDep = Annotated[Redis, Depends(get_redis)]
AuditServiceDep = Annotated[AuditService, Depends(get_audit_service)]
AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]
OrgServiceDep = Annotated[OrganizationService, Depends(get_org_service)]
ApiKeyServiceDep = Annotated[ApiKeyService, Depends(get_api_key_service)]
CurrentUserDep = Annotated[User, Depends(get_current_user)]
ClientIpDep = Annotated[str | None, Depends(get_client_ip)]
