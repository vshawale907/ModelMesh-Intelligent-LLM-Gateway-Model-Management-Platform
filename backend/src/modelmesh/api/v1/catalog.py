"""Dashboard APIs for provider registry health and model catalog management."""

from __future__ import annotations

import uuid
from typing import Any, cast

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from modelmesh.api.deps import CurrentUserDep, DbSessionDep
from modelmesh.core.exceptions import AuthorizationError, NotFoundError
from modelmesh.modules.catalog.models import Model, Provider
from modelmesh.providers.registry import ProviderRegistry

router = APIRouter(tags=["catalog"])


class ProviderOut(BaseModel):
    id: uuid.UUID
    slug: str
    display_name: str
    base_url: str
    is_enabled: bool
    is_local: bool
    healthy: bool
    health_detail: str
    latency_ms: int
    capabilities: dict[str, bool] = Field(default_factory=dict)


class ProviderPatchRequest(BaseModel):
    is_enabled: bool


class ModelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    provider_id: uuid.UUID
    provider_slug: str
    model_key: str
    display_name: str
    context_window: int
    input_cost_micro_usd_per_1k: int
    output_cost_micro_usd_per_1k: int
    capabilities: dict[str, Any]
    is_enabled: bool


class ModelPatchRequest(BaseModel):
    is_enabled: bool | None = None
    input_cost_micro_usd_per_1k: int | None = Field(default=None, ge=0)
    output_cost_micro_usd_per_1k: int | None = Field(default=None, ge=0)


def _registry(request: Request) -> ProviderRegistry:
    return cast(ProviderRegistry, request.app.state.provider_registry)


@router.get("/providers", response_model=list[ProviderOut])
async def list_providers(
    request: Request,
    _user: CurrentUserDep,
    session: DbSessionDep,
) -> list[ProviderOut]:
    """List registered providers merged with live adapter health checks (no secrets)."""
    registry = _registry(request)
    health_map = await registry.health_check_all()
    caps_map = registry.capabilities()
    rows = list((await session.scalars(select(Provider).order_by(Provider.slug.asc()))).all())

    output: list[ProviderOut] = []
    for row in rows:
        health = health_map.get(row.slug)
        caps = caps_map.get(row.slug)
        output.append(
            ProviderOut(
                id=row.id,
                slug=row.slug,
                display_name=row.display_name,
                base_url=row.base_url,
                is_enabled=row.is_enabled,
                is_local=row.is_local,
                healthy=health.healthy if health is not None else False,
                health_detail=health.detail if health is not None else "adapter_not_registered",
                latency_ms=health.latency_ms if health is not None else 0,
                capabilities=caps.model_dump() if caps is not None else {},
            )
        )
    return output


@router.patch("/providers/{provider_id}", response_model=ProviderOut)
async def update_provider(
    request: Request,
    provider_id: uuid.UUID,
    payload: ProviderPatchRequest,
    current_user: CurrentUserDep,
    session: DbSessionDep,
) -> ProviderOut:
    """Enable or disable a provider (platform admin only)."""
    if not current_user.is_platform_admin:
        raise AuthorizationError("Only platform administrators can modify global providers.")
    row = await session.get(Provider, provider_id)
    if row is None:
        raise NotFoundError("Provider not found.")
    row.is_enabled = payload.is_enabled
    await session.commit()

    registry = _registry(request)
    health_map = await registry.health_check_all()
    caps_map = registry.capabilities()
    health = health_map.get(row.slug)
    caps = caps_map.get(row.slug)
    return ProviderOut(
        id=row.id,
        slug=row.slug,
        display_name=row.display_name,
        base_url=row.base_url,
        is_enabled=row.is_enabled,
        is_local=row.is_local,
        healthy=health.healthy if health is not None else False,
        health_detail=health.detail if health is not None else "adapter_not_registered",
        latency_ms=health.latency_ms if health is not None else 0,
        capabilities=caps.model_dump() if caps is not None else {},
    )


@router.get("/models", response_model=list[ModelOut])
async def list_models(
    _user: CurrentUserDep,
    session: DbSessionDep,
) -> list[ModelOut]:
    """List catalog models with provider metadata and integer micro-USD pricing."""
    stmt = (
        select(Model, Provider)
        .join(Provider, Provider.id == Model.provider_id)
        .order_by(Provider.slug.asc(), Model.model_key.asc())
    )
    rows = (await session.execute(stmt)).all()
    return [
        ModelOut(
            id=model.id,
            provider_id=model.provider_id,
            provider_slug=provider.slug,
            model_key=model.model_key,
            display_name=model.display_name,
            context_window=model.context_window,
            input_cost_micro_usd_per_1k=model.input_cost_micro_usd_per_1k,
            output_cost_micro_usd_per_1k=model.output_cost_micro_usd_per_1k,
            capabilities=dict(model.capabilities),
            is_enabled=model.is_enabled,
        )
        for model, provider in rows
    ]


@router.patch("/models/{model_id}", response_model=ModelOut)
async def update_model(
    model_id: uuid.UUID,
    payload: ModelPatchRequest,
    current_user: CurrentUserDep,
    session: DbSessionDep,
) -> ModelOut:
    """Update model enabled flag or pricing (platform admin only)."""
    if not current_user.is_platform_admin:
        raise AuthorizationError("Only platform administrators can modify global models.")
    model = await session.get(Model, model_id)
    if model is None:
        raise NotFoundError("Model not found.")
    provider = await session.get(Provider, model.provider_id)
    if provider is None:
        raise NotFoundError("Provider not found.")

    if payload.is_enabled is not None:
        model.is_enabled = payload.is_enabled
    if payload.input_cost_micro_usd_per_1k is not None:
        model.input_cost_micro_usd_per_1k = payload.input_cost_micro_usd_per_1k
    if payload.output_cost_micro_usd_per_1k is not None:
        model.output_cost_micro_usd_per_1k = payload.output_cost_micro_usd_per_1k
    await session.commit()

    return ModelOut(
        id=model.id,
        provider_id=model.provider_id,
        provider_slug=provider.slug,
        model_key=model.model_key,
        display_name=model.display_name,
        context_window=model.context_window,
        input_cost_micro_usd_per_1k=model.input_cost_micro_usd_per_1k,
        output_cost_micro_usd_per_1k=model.output_cost_micro_usd_per_1k,
        capabilities=dict(model.capabilities),
        is_enabled=model.is_enabled,
    )
