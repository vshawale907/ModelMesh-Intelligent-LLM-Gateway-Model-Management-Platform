"""Developer playground endpoint executing real routed requests and persisting telemetry."""

from __future__ import annotations

import uuid
from typing import cast

from fastapi import APIRouter
from fastapi import Request as FastAPIRequest
from pydantic import BaseModel, Field
from sqlalchemy import select

from modelmesh.api.deps import CurrentUserDep, DbSessionDep, OrgServiceDep
from modelmesh.modules.api_keys.models import ApiKey
from modelmesh.modules.audit.models import Request, RequestAttempt
from modelmesh.modules.budgets.service import BudgetService, SqlAlchemyBudgetStore
from modelmesh.modules.catalog.models import Model, Provider
from modelmesh.modules.gateway.service import AllProvidersFailedError, GatewayService
from modelmesh.modules.organizations.rbac import OrgRole
from modelmesh.modules.resilience.circuit_breaker import CircuitBreakerRegistry
from modelmesh.modules.resilience.coordinator import ResilienceCoordinator
from modelmesh.modules.resilience.metrics import RoutingMetricsRecorder
from modelmesh.modules.routing.engine import RoutingEngine
from modelmesh.modules.routing.health import ModelHealthTracker
from modelmesh.modules.routing.models import RoutingPolicyRecord
from modelmesh.modules.routing.schemas import (
    ModelCandidate,
    RoutingContext,
    RoutingPolicy,
    RoutingStrategy,
    TaskType,
)
from modelmesh.modules.usage.calculator import (
    calculate_cost,
    estimate_max_request_cost_micro_usd,
    estimate_prompt_tokens,
)
from modelmesh.modules.usage.models import UsageRecord
from modelmesh.modules.usage.pricing import ModelPricingEntry
from modelmesh.providers.registry import ProviderRegistry
from modelmesh.providers.schemas import ChatMessage, ProviderRequest

router = APIRouter(prefix="/orgs/{org_id}/playground", tags=["playground"])


class PlaygroundChatRequest(BaseModel):
    mode: str = Field(default="auto", pattern="^(auto|explicit)$")
    provider: str | None = None
    model: str | None = None
    task_type: TaskType | None = None
    system_prompt: str | None = Field(default=None, max_length=8000)
    prompt: str = Field(min_length=1, max_length=32_000)
    temperature: float | None = Field(default=0.7, ge=0.0, le=2.0)
    max_tokens: int = Field(default=256, ge=1, le=4096)


class PlaygroundAttemptOut(BaseModel):
    attempt_number: int
    provider: str
    model: str
    outcome: str
    latency_ms: int
    is_retry: bool
    is_fallback: bool
    failure_category: str | None
    error_message_safe: str | None


class PlaygroundChatResponse(BaseModel):
    request_id: str
    provider: str
    model: str
    content: str
    finish_reason: str | None
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost_micro_usd: int
    latency_ms: int
    fallback_used: bool
    attempts: list[PlaygroundAttemptOut]


@router.post("/chat", response_model=PlaygroundChatResponse)
async def run_playground_chat(
    http_request: FastAPIRequest,
    org_id: uuid.UUID,
    payload: PlaygroundChatRequest,
    current_user: CurrentUserDep,
    org_service: OrgServiceDep,
    session: DbSessionDep,
) -> PlaygroundChatResponse:
    """Execute a real routed completion and record request, attempts, and usage."""
    await org_service.assert_org_role(
        org_id=org_id,
        user_id=current_user.id,
        minimum_role=OrgRole.DEVELOPER,
        is_platform_admin=current_user.is_platform_admin,
    )

    api_key = (
        await session.scalars(
            select(ApiKey)
            .where(ApiKey.organization_id == org_id, ApiKey.revoked_at.is_(None))
            .order_by(ApiKey.created_at.desc())
        )
    ).first()
    if api_key is None:
        from modelmesh.core.exceptions import ValidationError

        raise ValidationError(
            "Create at least one active API key for this organization before using the playground.",
            code="api_key_required",
        )

    catalog_rows = (
        await session.execute(
            select(Model, Provider)
            .join(Provider, Provider.id == Model.provider_id)
            .where(Model.is_enabled.is_(True), Provider.is_enabled.is_(True))
        )
    ).all()

    candidates: list[ModelCandidate] = []
    model_lookup: dict[tuple[str, str], Model] = {}
    for model_row, provider_row in catalog_rows:
        caps = {k for k, v in model_row.capabilities.items() if v} | {"chat_completions"}
        candidates.append(
            ModelCandidate(
                provider=provider_row.slug,
                model=model_row.model_key,
                context_window=model_row.context_window,
                input_cost_micro_usd_per_1k=model_row.input_cost_micro_usd_per_1k,
                output_cost_micro_usd_per_1k=model_row.output_cost_micro_usd_per_1k,
                capabilities=frozenset(caps),
                priority=10 if provider_row.slug == "mock" else 50,
            )
        )
        model_lookup[(provider_row.slug, model_row.model_key)] = model_row

    registry = cast(ProviderRegistry, http_request.app.state.provider_registry)
    breakers = cast(CircuitBreakerRegistry, http_request.app.state.circuit_breakers)
    health_tracker = cast(ModelHealthTracker, http_request.app.state.health_tracker)
    resilience = cast(ResilienceCoordinator, http_request.app.state.resilience_coordinator)
    metrics = cast(RoutingMetricsRecorder, http_request.app.state.routing_metrics)

    engine = RoutingEngine(
        candidates,
        registered_providers=frozenset(registry.list_names()),
        circuit_breakers=breakers,
        health_tracker=health_tracker,
    )
    gateway = GatewayService(
        registry,
        routing_engine=engine,
        circuit_breakers=breakers,
        health_tracker=health_tracker,
        resilience_coordinator=resilience,
        metrics=metrics,
    )

    saved_policy = (
        await session.scalars(
            select(RoutingPolicyRecord)
            .where(
                RoutingPolicyRecord.organization_id == org_id,
                RoutingPolicyRecord.is_enabled.is_(True),
            )
            .order_by(RoutingPolicyRecord.is_default.desc(), RoutingPolicyRecord.created_at.desc())
        )
    ).first()

    if payload.mode == "explicit" and payload.provider and payload.model:
        policy = RoutingPolicy(
            name="playground-explicit",
            strategy=RoutingStrategy.EXPLICIT,
            explicit_provider=payload.provider,
            explicit_model=payload.model,
            retry_max_attempts=1,
        )
    elif saved_policy is not None:
        fallback_chain = tuple(
            (str(item["provider"]), str(item["model"]))
            for item in saved_policy.fallback_chain_json
            if isinstance(item, dict) and "provider" in item and "model" in item
        )
        policy = RoutingPolicy(
            name=saved_policy.name,
            strategy=RoutingStrategy(saved_policy.strategy),
            task_type=payload.task_type
            or (TaskType(saved_policy.task_type) if saved_policy.task_type else None),
            explicit_provider=saved_policy.explicit_provider,
            explicit_model=saved_policy.explicit_model,
            fallback_chain=fallback_chain,
            retry_max_attempts=saved_policy.retry_max_attempts,
            request_deadline_seconds=saved_policy.timeout_ms / 1000.0,
        )
    else:
        policy = RoutingPolicy(
            name="playground-auto",
            strategy=RoutingStrategy.AUTO,
            task_type=payload.task_type,
            retry_max_attempts=1,
        )

    messages: list[ChatMessage] = []
    if payload.system_prompt and payload.system_prompt.strip():
        messages.append(ChatMessage(role="system", content=payload.system_prompt.strip()))
    messages.append(ChatMessage(role="user", content=payload.prompt))

    est_tokens = estimate_prompt_tokens([m.content for m in messages])
    req_id = str(getattr(http_request.state, "request_id", None) or f"req_{uuid.uuid4().hex}")

    # Phase A: reserve conservative upper bound in short DB transaction before outbound call.
    budget_service = BudgetService(SqlAlchemyBudgetStore(session))
    est_pricing = ModelPricingEntry(
        provider="estimate",
        model="estimate",
        input_cost_micro_usd_per_1k=max(
            (c.input_cost_micro_usd_per_1k for c in candidates), default=0
        ),
        output_cost_micro_usd_per_1k=max(
            (c.output_cost_micro_usd_per_1k for c in candidates), default=0
        ),
        version="catalog",
        effective_from=api_key.created_at,
    )
    reserved_micro_usd = estimate_max_request_cost_micro_usd(
        pricing=est_pricing,
        estimated_input_tokens=est_tokens,
        max_output_tokens=payload.max_tokens,
    )
    handle = await budget_service.reserve_for_request(
        organization_id=org_id,
        user_id=current_user.id,
        request_id=req_id,
        estimated_micro_usd=reserved_micro_usd,
    )
    await session.commit()

    provider_request = ProviderRequest(
        model=payload.model or "auto",
        messages=messages,
        temperature=payload.temperature,
        max_tokens=payload.max_tokens,
    )
    try:
        result = await gateway.execute_with_policy(
            request=provider_request,
            policy=policy,
            context=RoutingContext(
                organization_id=org_id,
                estimated_prompt_tokens=est_tokens,
                task_type=payload.task_type,
            ),
            request_id=req_id,
        )
    except AllProvidersFailedError as exc:
        await budget_service.release(handle=handle)
        failed_req = Request(
            request_id=req_id,
            organization_id=org_id,
            user_id=current_user.id,
            api_key_id=api_key.id,
            requested_model=payload.model or "auto",
            status="failed",
            http_status=503,
            fallback_used=any(a.is_fallback for a in exc.attempts),
            attempt_count=len(exc.attempts),
            latency_ms=sum(a.latency_ms for a in exc.attempts),
            error_code="all_providers_failed",
            metadata_redacted={"source": "playground", "strategy": policy.strategy.value},
        )
        session.add(failed_req)
        await session.flush()
        for att in exc.attempts:
            matched_model = model_lookup.get((att.provider, att.model))
            session.add(
                RequestAttempt(
                    gateway_request_id=failed_req.id,
                    model_id=matched_model.id if matched_model else None,
                    attempt_number=att.attempt_number,
                    provider_slug=att.provider,
                    model_key=att.model,
                    outcome=att.outcome,
                    http_status=att.http_status,
                    latency_ms=att.latency_ms,
                    error_class=att.failure_category,
                    error_message_safe=att.error_message_safe,
                    is_retry=att.is_retry,
                    is_fallback=att.is_fallback,
                )
            )
        await session.commit()
        raise

    # Phase B: settle exact cost and persist request, attempts, and usage record atomically.
    used_model = model_lookup.get((result.selected_provider, result.selected_model))
    prompt_toks = result.response.usage.prompt_tokens if result.response.usage else est_tokens
    completion_toks = result.response.usage.completion_tokens if result.response.usage else 0
    pricing_entry = ModelPricingEntry(
        provider=result.selected_provider,
        model=result.selected_model,
        input_cost_micro_usd_per_1k=used_model.input_cost_micro_usd_per_1k if used_model else 0,
        output_cost_micro_usd_per_1k=used_model.output_cost_micro_usd_per_1k if used_model else 0,
        version="catalog",
        effective_from=api_key.created_at,
    )
    cost = calculate_cost(
        pricing=pricing_entry,
        input_tokens=prompt_toks,
        output_tokens=completion_toks,
    )
    await budget_service.settle(handle=handle, actual_micro_usd=cost.estimated_cost_micro_usd)

    gw_req = Request(
        request_id=result.request_id,
        organization_id=org_id,
        user_id=current_user.id,
        api_key_id=api_key.id,
        requested_model=payload.model or "auto",
        final_provider=result.selected_provider,
        final_model=result.selected_model,
        status="succeeded",
        http_status=200,
        fallback_used=result.fallback_count > 0,
        attempt_count=result.attempt_count,
        latency_ms=result.total_latency_ms,
        prompt_tokens=prompt_toks,
        completion_tokens=completion_toks,
        cost_micro_usd=cost.estimated_cost_micro_usd,
        metadata_redacted={
            "source": "playground",
            "strategy": policy.strategy.value,
            "selection_reason": result.routing_decision.selection_reason,
        },
    )
    session.add(gw_req)
    await session.flush()

    final_attempt_id: uuid.UUID | None = None
    for att in result.attempts:
        matched_model = model_lookup.get((att.provider, att.model))
        attempt_row = RequestAttempt(
            gateway_request_id=gw_req.id,
            model_id=matched_model.id if matched_model else None,
            attempt_number=att.attempt_number,
            provider_slug=att.provider,
            model_key=att.model,
            outcome=att.outcome,
            http_status=att.http_status,
            latency_ms=att.latency_ms,
            error_class=att.failure_category,
            error_message_safe=att.error_message_safe,
            is_retry=att.is_retry,
            is_fallback=att.is_fallback,
        )
        session.add(attempt_row)
        await session.flush()
        if att.outcome == "success":
            final_attempt_id = attempt_row.id

    session.add(
        UsageRecord(
            gateway_request_id=gw_req.id,
            organization_id=org_id,
            user_id=current_user.id,
            api_key_id=api_key.id,
            model_id=used_model.id if used_model else None,
            prompt_tokens=prompt_toks,
            completion_tokens=completion_toks,
            total_tokens=prompt_toks + completion_toks,
            cost_micro_usd=cost.estimated_cost_micro_usd,
            pricing_version=cost.pricing_version,
            provider_attempt_id=final_attempt_id,
            provider_slug=result.selected_provider,
            model_key=result.selected_model,
            request_duration_ms=result.total_latency_ms,
        )
    )
    await session.commit()

    return PlaygroundChatResponse(
        request_id=result.request_id,
        provider=result.selected_provider,
        model=result.selected_model,
        content=result.response.content,
        finish_reason=result.response.finish_reason,
        prompt_tokens=prompt_toks,
        completion_tokens=completion_toks,
        total_tokens=prompt_toks + completion_toks,
        estimated_cost_micro_usd=cost.estimated_cost_micro_usd,
        latency_ms=result.total_latency_ms,
        fallback_used=result.fallback_count > 0,
        attempts=[
            PlaygroundAttemptOut(
                attempt_number=att.attempt_number,
                provider=att.provider,
                model=att.model,
                outcome=att.outcome,
                latency_ms=att.latency_ms,
                is_retry=att.is_retry,
                is_fallback=att.is_fallback,
                failure_category=att.failure_category,
                error_message_safe=att.error_message_safe,
            )
            for att in result.attempts
        ],
    )
