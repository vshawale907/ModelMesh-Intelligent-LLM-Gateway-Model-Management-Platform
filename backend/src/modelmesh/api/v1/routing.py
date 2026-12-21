"""Organization-scoped CRUD routes for deterministic routing policies."""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from modelmesh.api.deps import (
    AuditServiceDep,
    ClientIpDep,
    CurrentUserDep,
    DbSessionDep,
    OrgServiceDep,
)
from modelmesh.core.exceptions import NotFoundError
from modelmesh.modules.organizations.rbac import OrgRole
from modelmesh.modules.routing.models import RoutingPolicyRecord
from modelmesh.modules.routing.schemas import RoutingStrategy, TaskType

router = APIRouter(prefix="/orgs/{org_id}/routing-policies", tags=["routing"])


class FallbackTargetDTO(BaseModel):
    provider: str = Field(min_length=1, max_length=64)
    model: str = Field(min_length=1, max_length=160)


class RoutingPolicyCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    alias: str = Field(min_length=2, max_length=80)
    strategy: RoutingStrategy = RoutingStrategy.AUTO
    task_type: TaskType | None = None
    explicit_provider: str | None = None
    explicit_model: str | None = None
    fallback_chain: list[FallbackTargetDTO] = Field(default_factory=list)
    retry_max_attempts: int = Field(default=2, ge=0, le=5)
    timeout_ms: int = Field(default=30_000, ge=500, le=300_000)
    is_default: bool = False


class RoutingPolicyUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    strategy: RoutingStrategy | None = None
    task_type: TaskType | None = None
    explicit_provider: str | None = None
    explicit_model: str | None = None
    fallback_chain: list[FallbackTargetDTO] | None = None
    retry_max_attempts: int | None = Field(default=None, ge=0, le=5)
    timeout_ms: int | None = Field(default=None, ge=500, le=300_000)
    is_default: bool | None = None
    is_enabled: bool | None = None


class RoutingPolicyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    alias: str
    strategy: str
    task_type: str | None
    explicit_provider: str | None
    explicit_model: str | None
    fallback_chain: list[FallbackTargetDTO]
    retry_max_attempts: int
    timeout_ms: int
    is_default: bool
    is_enabled: bool
    created_at: datetime
    updated_at: datetime


def _to_out(record: RoutingPolicyRecord) -> RoutingPolicyOut:
    return RoutingPolicyOut(
        id=record.id,
        organization_id=record.organization_id,
        name=record.name,
        alias=record.alias,
        strategy=record.strategy,
        task_type=record.task_type,
        explicit_provider=record.explicit_provider,
        explicit_model=record.explicit_model,
        fallback_chain=[
            FallbackTargetDTO(provider=str(item["provider"]), model=str(item["model"]))
            for item in record.fallback_chain_json
            if isinstance(item, dict) and "provider" in item and "model" in item
        ],
        retry_max_attempts=record.retry_max_attempts,
        timeout_ms=record.timeout_ms,
        is_default=record.is_default,
        is_enabled=record.is_enabled,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


@router.get("", response_model=list[RoutingPolicyOut])
async def list_routing_policies(
    org_id: uuid.UUID,
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
    session: DbSessionDep,
) -> list[RoutingPolicyOut]:
    await org_service.assert_org_role(
        org_id=org_id,
        user_id=current_user.id,
        minimum_role=OrgRole.VIEWER,
        is_platform_admin=current_user.is_platform_admin,
    )
    stmt = (
        select(RoutingPolicyRecord)
        .where(RoutingPolicyRecord.organization_id == org_id)
        .order_by(RoutingPolicyRecord.is_default.desc(), RoutingPolicyRecord.created_at.desc())
    )
    records = list((await session.scalars(stmt)).all())
    return [_to_out(record) for record in records]


@router.post("", response_model=RoutingPolicyOut, status_code=status.HTTP_201_CREATED)
async def create_routing_policy(
    org_id: uuid.UUID,
    payload: RoutingPolicyCreateRequest,
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
    audit_service: AuditServiceDep,
    session: DbSessionDep,
    client_ip: ClientIpDep,
) -> RoutingPolicyOut:
    await org_service.assert_org_role(
        org_id=org_id,
        user_id=current_user.id,
        minimum_role=OrgRole.ADMIN,
        is_platform_admin=current_user.is_platform_admin,
    )
    record = RoutingPolicyRecord(
        organization_id=org_id,
        name=payload.name.strip(),
        alias=payload.alias.strip().lower(),
        strategy=payload.strategy.value,
        task_type=payload.task_type.value if payload.task_type else None,
        explicit_provider=payload.explicit_provider,
        explicit_model=payload.explicit_model,
        fallback_chain_json=[item.model_dump() for item in payload.fallback_chain],
        retry_max_attempts=payload.retry_max_attempts,
        timeout_ms=payload.timeout_ms,
        is_default=payload.is_default,
        is_enabled=True,
    )
    session.add(record)
    await session.flush()
    await audit_service.record(
        organization_id=org_id,
        actor_user_id=current_user.id,
        action="routing_policy.created",
        resource_type="routing_policy",
        resource_id=str(record.id),
        ip_address=client_ip,
        diff={"alias": record.alias, "strategy": record.strategy},
    )
    await session.commit()
    return _to_out(record)


@router.patch("/{policy_id}", response_model=RoutingPolicyOut)
async def update_routing_policy(
    org_id: uuid.UUID,
    policy_id: uuid.UUID,
    payload: RoutingPolicyUpdateRequest,
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
    audit_service: AuditServiceDep,
    session: DbSessionDep,
    client_ip: ClientIpDep,
) -> RoutingPolicyOut:
    await org_service.assert_org_role(
        org_id=org_id,
        user_id=current_user.id,
        minimum_role=OrgRole.ADMIN,
        is_platform_admin=current_user.is_platform_admin,
    )
    stmt = select(RoutingPolicyRecord).where(
        RoutingPolicyRecord.id == policy_id,
        RoutingPolicyRecord.organization_id == org_id,
    )
    record = (await session.scalars(stmt)).first()
    if record is None:
        raise NotFoundError("Routing policy not found.")

    if payload.name is not None:
        record.name = payload.name.strip()
    if payload.strategy is not None:
        record.strategy = payload.strategy.value
    if "task_type" in payload.model_fields_set:
        record.task_type = payload.task_type.value if payload.task_type else None
    if "explicit_provider" in payload.model_fields_set:
        record.explicit_provider = payload.explicit_provider
    if "explicit_model" in payload.model_fields_set:
        record.explicit_model = payload.explicit_model
    if payload.fallback_chain is not None:
        record.fallback_chain_json = [item.model_dump() for item in payload.fallback_chain]
    if payload.retry_max_attempts is not None:
        record.retry_max_attempts = payload.retry_max_attempts
    if payload.timeout_ms is not None:
        record.timeout_ms = payload.timeout_ms
    if payload.is_default is not None:
        record.is_default = payload.is_default
    if payload.is_enabled is not None:
        record.is_enabled = payload.is_enabled

    await audit_service.record(
        organization_id=org_id,
        actor_user_id=current_user.id,
        action="routing_policy.updated",
        resource_type="routing_policy",
        resource_id=str(record.id),
        ip_address=client_ip,
        diff={"strategy": record.strategy, "is_enabled": record.is_enabled},
    )
    await session.commit()
    return _to_out(record)


@router.delete("/{policy_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_routing_policy(
    org_id: uuid.UUID,
    policy_id: uuid.UUID,
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
    audit_service: AuditServiceDep,
    session: DbSessionDep,
    client_ip: ClientIpDep,
) -> Response:
    await org_service.assert_org_role(
        org_id=org_id,
        user_id=current_user.id,
        minimum_role=OrgRole.ADMIN,
        is_platform_admin=current_user.is_platform_admin,
    )
    stmt = select(RoutingPolicyRecord).where(
        RoutingPolicyRecord.id == policy_id,
        RoutingPolicyRecord.organization_id == org_id,
    )
    record = (await session.scalars(stmt)).first()
    if record is None:
        raise NotFoundError("Routing policy not found.")
    await session.delete(record)
    await audit_service.record(
        organization_id=org_id,
        actor_user_id=current_user.id,
        action="routing_policy.deleted",
        resource_type="routing_policy",
        resource_id=str(policy_id),
        ip_address=client_ip,
    )
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
