"""Organization-scoped REST routes for deterministic benchmark suites and runs."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any, cast

from fastapi import APIRouter, status
from fastapi import Request as FastAPIRequest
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
from modelmesh.modules.benchmarks.models import BenchmarkResult, BenchmarkRun, BenchmarkSuite
from modelmesh.modules.benchmarks.runner import (
    BenchmarkItem,
    BenchmarkRunner,
    BenchmarkTarget,
    EvaluatorType,
)
from modelmesh.modules.organizations.rbac import OrgRole
from modelmesh.providers.registry import ProviderRegistry

router = APIRouter(prefix="/orgs/{org_id}/benchmarks", tags=["benchmarks"])


class BenchmarkPromptDTO(BaseModel):
    prompt_id: str = Field(min_length=1, max_length=64)
    prompt: str = Field(min_length=1, max_length=8000)
    evaluator: EvaluatorType = "exact_match"
    expected_text: str | None = None
    required_keywords: list[str] = Field(default_factory=list)
    required_json_keys: list[str] = Field(default_factory=list)
    regex_pattern: str | None = None
    system_prompt: str | None = None


class BenchmarkSuiteCreateRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=500)
    prompts: list[BenchmarkPromptDTO] = Field(min_length=1, max_length=100)


class BenchmarkSuiteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    description: str
    prompts_json: list[dict[str, Any]]
    created_at: datetime


class BenchmarkTargetDTO(BaseModel):
    provider: str = Field(min_length=1, max_length=64)
    model: str = Field(min_length=1, max_length=160)


class BenchmarkRunCreateRequest(BaseModel):
    suite_id: uuid.UUID
    targets: list[BenchmarkTargetDTO] = Field(min_length=1, max_length=10)
    max_tokens: int = Field(default=256, ge=1, le=2048)


class BenchmarkSummaryOut(BaseModel):
    provider: str
    model: str
    total_items: int
    succeeded_items: int
    error_rate: float
    avg_latency_ms: float
    p95_latency_ms: int
    total_tokens: int
    total_estimated_cost_micro_usd: int
    avg_score: float
    exact_match_accuracy: float | None


class BenchmarkRunOut(BaseModel):
    id: uuid.UUID
    suite_id: uuid.UUID
    status: str
    targets: list[BenchmarkTargetDTO]
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    summaries: list[BenchmarkSummaryOut] = Field(default_factory=list)


@router.get("/suites", response_model=list[BenchmarkSuiteOut])
async def list_benchmark_suites(
    org_id: uuid.UUID,
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
    session: DbSessionDep,
) -> list[BenchmarkSuiteOut]:
    await org_service.assert_org_role(
        org_id=org_id,
        user_id=current_user.id,
        minimum_role=OrgRole.VIEWER,
        is_platform_admin=current_user.is_platform_admin,
    )
    stmt = (
        select(BenchmarkSuite)
        .where(BenchmarkSuite.organization_id == org_id)
        .order_by(BenchmarkSuite.created_at.desc())
    )
    rows = list((await session.scalars(stmt)).all())
    return [BenchmarkSuiteOut.model_validate(row) for row in rows]


@router.post("/suites", response_model=BenchmarkSuiteOut, status_code=status.HTTP_201_CREATED)
async def create_benchmark_suite(
    org_id: uuid.UUID,
    payload: BenchmarkSuiteCreateRequest,
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
    audit_service: AuditServiceDep,
    session: DbSessionDep,
    client_ip: ClientIpDep,
) -> BenchmarkSuiteOut:
    await org_service.assert_org_role(
        org_id=org_id,
        user_id=current_user.id,
        minimum_role=OrgRole.DEVELOPER,
        is_platform_admin=current_user.is_platform_admin,
    )
    suite = BenchmarkSuite(
        id=uuid.uuid4(),
        organization_id=org_id,
        name=payload.name.strip(),
        description=payload.description.strip(),
        prompts_json=[item.model_dump() for item in payload.prompts],
        created_at=datetime.now(tz=UTC),
    )
    session.add(suite)
    await session.flush()
    await audit_service.record(
        organization_id=org_id,
        actor_user_id=current_user.id,
        action="benchmark_suite.created",
        resource_type="benchmark_suite",
        resource_id=str(suite.id),
        ip_address=client_ip,
        diff={"name": suite.name, "prompt_count": len(payload.prompts)},
    )
    await session.commit()
    return BenchmarkSuiteOut.model_validate(suite)


@router.post("/runs", response_model=BenchmarkRunOut, status_code=status.HTTP_201_CREATED)
async def execute_benchmark_run(
    http_request: FastAPIRequest,
    org_id: uuid.UUID,
    payload: BenchmarkRunCreateRequest,
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
    session: DbSessionDep,
) -> BenchmarkRunOut:
    await org_service.assert_org_role(
        org_id=org_id,
        user_id=current_user.id,
        minimum_role=OrgRole.DEVELOPER,
        is_platform_admin=current_user.is_platform_admin,
    )
    suite = (
        await session.scalars(
            select(BenchmarkSuite).where(
                BenchmarkSuite.id == payload.suite_id,
                BenchmarkSuite.organization_id == org_id,
            )
        )
    ).first()
    if suite is None:
        raise NotFoundError("Benchmark suite not found.")

    started = datetime.now(tz=UTC)
    run = BenchmarkRun(
        id=uuid.uuid4(),
        suite_id=suite.id,
        created_by_user_id=current_user.id,
        status="running",
        targets_json=[t.model_dump() for t in payload.targets],
        started_at=started,
        created_at=started,
    )
    session.add(run)
    await session.commit()

    dataset = [
        BenchmarkItem(
            prompt_id=str(raw["prompt_id"]),
            prompt=str(raw["prompt"]),
            evaluator=raw.get("evaluator", "exact_match"),
            expected_text=raw.get("expected_text"),
            required_keywords=tuple(raw.get("required_keywords", ())),
            required_json_keys=tuple(raw.get("required_json_keys", ())),
            regex_pattern=raw.get("regex_pattern"),
            system_prompt=raw.get("system_prompt"),
        )
        for raw in suite.prompts_json
    ]
    targets = [BenchmarkTarget(provider=t.provider, model=t.model) for t in payload.targets]
    registry = cast(ProviderRegistry, http_request.app.state.provider_registry)
    report = await BenchmarkRunner(registry).run(
        dataset_name=suite.name,
        dataset=dataset,
        targets=targets,
        max_tokens=payload.max_tokens,
    )

    for idx, item_res in enumerate(report.items):
        session.add(
            BenchmarkResult(
                run_id=run.id,
                provider_slug=item_res.provider,
                model_key=item_res.model,
                prompt_index=idx,
                status="succeeded" if item_res.succeeded else "failed",
                latency_ms=item_res.latency_ms,
                prompt_tokens=item_res.prompt_tokens,
                completion_tokens=item_res.completion_tokens,
                cost_micro_usd=item_res.estimated_cost_micro_usd,
                error_code=item_res.error_code,
                metrics_json={
                    "prompt_id": item_res.prompt_id,
                    "evaluator": item_res.evaluator,
                    "score": item_res.score,
                    "exact_match_score": item_res.exact_match_score,
                },
            )
        )

    run.status = "completed"
    run.completed_at = datetime.now(tz=UTC)
    await session.commit()

    return BenchmarkRunOut(
        id=run.id,
        suite_id=run.suite_id,
        status=run.status,
        targets=payload.targets,
        started_at=run.started_at,
        completed_at=run.completed_at,
        created_at=run.created_at,
        summaries=[
            BenchmarkSummaryOut(
                provider=s.provider,
                model=s.model,
                total_items=s.total_items,
                succeeded_items=s.succeeded_items,
                error_rate=s.error_rate,
                avg_latency_ms=s.avg_latency_ms,
                p95_latency_ms=s.p95_latency_ms,
                total_tokens=s.total_tokens,
                total_estimated_cost_micro_usd=s.total_estimated_cost_micro_usd,
                avg_score=s.avg_score,
                exact_match_accuracy=s.exact_match_accuracy,
            )
            for s in report.summaries
        ],
    )
