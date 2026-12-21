"""Thin HTTP routes for authentication and current user profile."""

from __future__ import annotations

from fastapi import APIRouter, Response, status

from modelmesh.api.deps import AuthServiceDep, CurrentUserDep, DbSessionDep
from modelmesh.modules.auth.schemas import (
    CurrentUserResponse,
    LoginRequest,
    LogoutRequest,
    RefreshTokenRequest,
    RegisterRequest,
    TokenPairResponse,
    UserResponse,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: RegisterRequest,
    auth_service: AuthServiceDep,
    session: DbSessionDep,
) -> UserResponse:
    """Register a new standard user account."""
    user = await auth_service.register(payload)
    await session.commit()
    return UserResponse.model_validate(user)


@router.post("/login", response_model=TokenPairResponse)
async def login(
    payload: LoginRequest,
    auth_service: AuthServiceDep,
) -> TokenPairResponse:
    """Authenticate with email and password and issue JWT access/refresh tokens."""
    return await auth_service.login(payload)


@router.post("/refresh", response_model=TokenPairResponse)
async def refresh_tokens(
    payload: RefreshTokenRequest,
    auth_service: AuthServiceDep,
) -> TokenPairResponse:
    """Rotate a valid refresh token and issue a fresh token pair."""
    return await auth_service.refresh(payload.refresh_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    payload: LogoutRequest,
    auth_service: AuthServiceDep,
) -> Response:
    """Revoke the provided refresh token."""
    await auth_service.logout(payload.refresh_token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=CurrentUserResponse)
async def get_me(
    current_user: CurrentUserDep,
    auth_service: AuthServiceDep,
) -> CurrentUserResponse:
    """Return the authenticated user's profile and organization memberships."""
    return await auth_service.get_current_user_profile(current_user)
