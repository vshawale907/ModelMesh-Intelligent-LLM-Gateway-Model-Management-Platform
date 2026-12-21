"""Liveness and readiness health probe endpoints."""

from __future__ import annotations

import asyncio
from typing import Literal

from fastapi import APIRouter, Response, status
from pydantic import BaseModel

from modelmesh.api.deps import DbManagerDep, RedisManagerDep, SettingsDep

router = APIRouter(prefix="/health", tags=["health"])


class LivenessResponse(BaseModel):
    status: Literal["ok"]
    service: str
    environment: str


class DependencyChecks(BaseModel):
    database: Literal["ok", "unavailable"]
    redis: Literal["ok", "unavailable"]


class ReadinessResponse(BaseModel):
    status: Literal["ready", "not_ready"]
    checks: DependencyChecks


@router.get("/live", response_model=LivenessResponse, summary="Process liveness probe")
async def liveness(settings: SettingsDep) -> LivenessResponse:
    """Confirm the API process is running without touching external dependencies."""
    return LivenessResponse(
        status="ok",
        service=settings.app_name,
        environment=settings.app_env.value,
    )


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    summary="Dependency readiness probe",
    responses={status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessResponse}},
)
async def readiness(
    response: Response,
    settings: SettingsDep,
    db_manager: DbManagerDep,
    redis_manager: RedisManagerDep,
) -> ReadinessResponse:
    """Verify PostgreSQL and Redis connectivity concurrently."""
    timeout = settings.health_check_timeout_seconds
    db_ok, redis_ok = await asyncio.gather(
        db_manager.check_health(timeout_seconds=timeout),
        redis_manager.check_health(timeout_seconds=timeout),
    )

    is_ready = db_ok and redis_ok
    if not is_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return ReadinessResponse(
        status="ready" if is_ready else "not_ready",
        checks=DependencyChecks(
            database="ok" if db_ok else "unavailable",
            redis="ok" if redis_ok else "unavailable",
        ),
    )
