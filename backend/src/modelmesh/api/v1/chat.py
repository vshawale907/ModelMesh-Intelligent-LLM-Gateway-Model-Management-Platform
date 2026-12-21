"""Public OpenAI-compatible gateway data-plane routes authenticated with developer API keys."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Header, Response
from fastapi import Request as FastAPIRequest
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from modelmesh.api.deps import (
    ApiKeyServiceDep,
    DbSessionDep,
    RedisManagerDep,
    SettingsDep,
    extract_bearer_token,
)
from modelmesh.core.exceptions import (
    BudgetExceededError,
    RateLimitExceededError,
    ValidationError,
)
from modelmesh.core.telemetry import (
    record_budget_rejection,
    record_gateway_request,
    record_provider_attempt,
    record_rate_limit_hit,
)
from modelmesh.modules.api_keys.models import ApiKey
from modelmesh.modules.audit.models import Request, RequestAttempt
from modelmesh.modules.budgets.service import BudgetService, SqlAlchemyBudgetStore
from modelmesh.modules.catalog.models import Model, Provider
from modelmesh.modules.gateway.idempotency import (
    IdempotencyStoreProtocol,
    RedisIdempotencyStore,
)
from modelmesh.modules.gateway.schemas import (
    ChatCompletionRequest,
    ChatCompletionResponse,
    GatewayModelCard,
    GatewayModelListResponse,
)
from modelmesh.modules.gateway.service import AllProvidersFailedError, GatewayService
from modelmesh.modules.gateway.streaming import stream_as_openai_sse
from modelmesh.modules.rate_limit.limiter import RateLimiterService, RedisTokenBucketBackend
from modelmesh.modules.resilience.circuit_breaker import CircuitBreakerRegistry
from modelmesh.modules.resilience.coordinator import ResilienceCoordinator
from modelmesh.modules.resilience.metrics import RoutingMetricsRecorder
from modelmesh.modules.routing.engine import RoutingEngine
from modelmesh.modules.routing.health import ModelHealthTracker
from modelmesh.modules.routing.schemas import (
    ModelCandidate,
    RoutingContext,
    RoutingPolicy,
    RoutingStrategy,
)
from modelmesh.modules.usage.calculator import (
    calculate_cost,
    estimate_max_request_cost_micro_usd,
    estimate_prompt_tokens,
)
from modelmesh.modules.usage.models import UsageRecord
from modelmesh.modules.usage.pricing import ModelPricingEntry
from modelmesh.providers.registry import ProviderRegistry
from modelmesh.providers.schemas import ProviderRequest

router = APIRouter(prefix="/v1", tags=["gateway"])


def get_rate_limiter(
    redis_manager: RedisManagerDep,
) -> RateLimiterService:
    return RateLimiterService(
        RedisTokenBucketBackend(redis_manager.client),
        redis_manager.keys,
    )


def get_idempotency_store(
    redis_manager: RedisManagerDep,
) -> IdempotencyStoreProtocol:
    return RedisIdempotencyStore(redis_manager.client, redis_manager.keys)


def get_gateway_budget_service(
    session: DbSessionDep,
) -> BudgetService:
    return BudgetService(SqlAlchemyBudgetStore(session))


async def get_authenticated_api_key(
    token: Annotated[str, Depends(extract_bearer_token)],
    api_key_service: ApiKeyServiceDep,
) -> ApiKey:
    return await api_key_service.verify_plaintext_key(token)


AuthenticatedApiKeyDep = Annotated[ApiKey, Depends(get_authenticated_api_key)]
RateLimiterDep = Annotated[RateLimiterService, Depends(get_rate_limiter)]
IdempotencyStoreDep = Annotated[IdempotencyStoreProtocol, Depends(get_idempotency_store)]
BudgetServiceDep = Annotated[BudgetService, Depends(get_gateway_budget_service)]


@router.get("/models", response_model=GatewayModelListResponse)
async def list_gateway_models(
    api_key: AuthenticatedApiKeyDep,
    api_key_service: ApiKeyServiceDep,
    session: DbSessionDep,
) -> GatewayModelListResponse:
    """List enabled models permitted for the authenticated API key."""
    api_key_service.assert_scope(api_key, "models:read")
    stmt = (
        select(Model, Provider)
        .join(Provider, Provider.id == Model.provider_id)
        .where(Model.is_enabled.is_(True), Provider.is_enabled.is_(True))
        .order_by(Provider.slug.asc(), Model.model_key.asc())
    )
    rows = (await session.execute(stmt)).all()
    cards = [
        GatewayModelCard(
            id=model.model_key,
            owned_by=provider.slug,
            context_window=model.context_window,
        )
        for model, provider in rows
        if api_key.allowed_models is None or model.model_key in api_key.allowed_models
    ]
    return GatewayModelListResponse(data=cards)


@router.post("/chat/completions", response_model=None)
async def create_chat_completion(
    http_request: FastAPIRequest,
    response: Response,
    payload: ChatCompletionRequest,
    api_key: AuthenticatedApiKeyDep,
    api_key_service: ApiKeyServiceDep,
    settings: SettingsDep,
    rate_limiter: RateLimiterDep,
    idempotency_store: IdempotencyStoreDep,
    budget_service: BudgetServiceDep,
    session: DbSessionDep,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> ChatCompletionResponse | StreamingResponse:
    """Execute a unified, rate-limited, budgeted, routed chat completion (JSON or SSE)."""
    api_key_service.assert_scope(api_key, "chat:completions")
    if payload.model != "auto":
        api_key_service.assert_model_allowed(api_key, payload.model)

    org_id_str = str(api_key.organization_id)
    if not payload.stream and idempotency_key and idempotency_key.strip():
        cached = await idempotency_store.get(
            organization_id=org_id_str,
            key=idempotency_key,
        )
        if cached is not None:
            response.headers["X-ModelMesh-Idempotent-Replay"] = "true"
            return ChatCompletionResponse.model_validate(cached)

    est_input_tokens = estimate_prompt_tokens([m.content for m in payload.messages])
    rpm_limit = api_key.rate_limit_rpm_override or 60
    tpm_limit = api_key.rate_limit_tpm_override or 100_000
    try:
        rl_result = await rate_limiter.check_and_consume(
            organization_id=org_id_str,
            user_id=str(api_key.created_by_user_id),
            api_key_id=str(api_key.id),
            api_key_rpm=rpm_limit,
            api_key_tpm=tpm_limit,
            estimated_tokens=est_input_tokens + (payload.max_tokens or 256),
        )
    except RateLimitExceededError as exc:
        record_rate_limit_hit(
            scope=str(exc.details.get("scope", "api_key")),
            metric=str(exc.details.get("metric", "rpm")),
        )
        raise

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
        if api_key.allowed_models is not None and model_row.model_key not in api_key.allowed_models:
            continue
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

    req_id = str(getattr(http_request.state, "request_id", None) or f"req_{uuid.uuid4().hex}")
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
    reserved_micro = estimate_max_request_cost_micro_usd(
        pricing=est_pricing,
        estimated_input_tokens=est_input_tokens,
        max_output_tokens=payload.max_tokens or 256,
    )
    try:
        handle = await budget_service.reserve_for_request(
            organization_id=api_key.organization_id,
            user_id=api_key.created_by_user_id,
            request_id=req_id,
            estimated_micro_usd=reserved_micro,
        )
    except BudgetExceededError as exc:
        record_budget_rejection(scope=str(exc.details.get("scope", "organization")))
        raise
    await session.commit()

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
    policy = (
        RoutingPolicy(name="v1-auto", strategy=RoutingStrategy.AUTO)
        if payload.model == "auto"
        else RoutingPolicy(
            name="v1-explicit",
            strategy=RoutingStrategy.EXPLICIT,
            explicit_model=payload.model,
        )
    )
    provider_req = ProviderRequest(
        model=payload.model,
        messages=payload.messages,
        temperature=payload.temperature,
        max_tokens=payload.max_tokens,
        top_p=payload.top_p,
        stop=payload.to_stop_list(),
        timeout_seconds=settings.default_provider_timeout_seconds,
    )

    if payload.stream:
        plan = engine.select_candidates(
            policy=policy,
            context=RoutingContext(
                organization_id=api_key.organization_id,
                estimated_prompt_tokens=est_input_tokens,
            ),
        )
        selected = next(
            (
                cand
                for cand in plan.ordered_candidates
                if registry.get(cand.provider).capabilities.streaming
            ),
            None,
        )
        if selected is None:
            await budget_service.release(handle=handle)
            await session.commit()
            raise ValidationError(
                "No streaming-capable provider is available for the requested model.",
                code="stream_not_supported",
            )
        provider_adapter = registry.get(selected.provider)
        stream_req = provider_req.model_copy(update={"model": selected.model})

        async def _sse_with_settle() -> AsyncIterator[str]:
            final_usage: dict[str, object] | None = None
            stream_start = time.monotonic()
            used_model_row = model_lookup.get((selected.provider, selected.model))
            try:
                async for frame in stream_as_openai_sse(
                    provider_adapter.stream_chat_completion(stream_req),
                    request_id=req_id,
                ):
                    if '"usage":' in frame:
                        raw_obj = json.loads(frame.removeprefix("data: ").strip())
                        usage_candidate = raw_obj.get("usage")
                        if isinstance(usage_candidate, dict):
                            final_usage = usage_candidate
                    yield frame
            except Exception as exc:
                stream_ms = max(0, round((time.monotonic() - stream_start) * 1000))
                err_class = type(exc).__name__
                await resilience.record_failure(
                    selected.provider,
                    selected.model,
                    retryable=True,
                )
                record_provider_attempt(
                    provider=selected.provider,
                    model=selected.model,
                    outcome="error",
                    duration_seconds=stream_ms / 1000.0,
                    error_class=err_class,
                )
                record_gateway_request(
                    provider=selected.provider,
                    model=selected.model,
                    status="failed",
                    fallback_used=False,
                    duration_seconds=stream_ms / 1000.0,
                )
                await budget_service.release(handle=handle)
                failed_req = Request(
                    request_id=req_id,
                    organization_id=api_key.organization_id,
                    user_id=api_key.created_by_user_id,
                    api_key_id=api_key.id,
                    requested_model=payload.model,
                    final_provider=selected.provider,
                    final_model=selected.model,
                    status="failed",
                    http_status=502,
                    fallback_used=False,
                    attempt_count=1,
                    latency_ms=stream_ms,
                    error_code="stream_error",
                    metadata_redacted={
                        "source": "gateway_v1",
                        "stream": True,
                        "strategy": policy.strategy.value,
                    },
                )
                session.add(failed_req)
                await session.flush()
                session.add(
                    RequestAttempt(
                        gateway_request_id=failed_req.id,
                        model_id=used_model_row.id if used_model_row else None,
                        attempt_number=1,
                        provider_slug=selected.provider,
                        model_key=selected.model,
                        outcome="error",
                        latency_ms=stream_ms,
                        error_class=err_class,
                        error_message_safe="Upstream streaming response failed.",
                        is_retry=False,
                        is_fallback=False,
                    )
                )
                await session.commit()
                raise

            stream_ms = max(0, round((time.monotonic() - stream_start) * 1000))
            in_tok = (
                int(str(final_usage["prompt_tokens"]))
                if final_usage is not None and "prompt_tokens" in final_usage
                else est_input_tokens
            )
            out_tok = (
                int(str(final_usage["completion_tokens"]))
                if final_usage is not None and "completion_tokens" in final_usage
                else 0
            )
            p_entry = ModelPricingEntry(
                provider=selected.provider,
                model=selected.model,
                input_cost_micro_usd_per_1k=(
                    used_model_row.input_cost_micro_usd_per_1k if used_model_row else 0
                ),
                output_cost_micro_usd_per_1k=(
                    used_model_row.output_cost_micro_usd_per_1k if used_model_row else 0
                ),
                version="catalog",
                effective_from=api_key.created_at,
            )
            settled_cost = calculate_cost(
                pricing=p_entry,
                input_tokens=in_tok,
                output_tokens=out_tok,
            )
            await resilience.record_success(
                selected.provider,
                selected.model,
                latency_ms=stream_ms,
            )
            record_provider_attempt(
                provider=selected.provider,
                model=selected.model,
                outcome="success",
                duration_seconds=stream_ms / 1000.0,
            )
            record_gateway_request(
                provider=selected.provider,
                model=selected.model,
                status="succeeded",
                fallback_used=False,
                duration_seconds=stream_ms / 1000.0,
                prompt_tokens=in_tok,
                completion_tokens=out_tok,
                estimated_cost_micro_usd=settled_cost.estimated_cost_micro_usd,
            )
            await budget_service.settle(
                handle=handle, actual_micro_usd=settled_cost.estimated_cost_micro_usd
            )
            gw_stream_req = Request(
                request_id=req_id,
                organization_id=api_key.organization_id,
                user_id=api_key.created_by_user_id,
                api_key_id=api_key.id,
                requested_model=payload.model,
                final_provider=selected.provider,
                final_model=selected.model,
                status="succeeded",
                http_status=200,
                fallback_used=False,
                attempt_count=1,
                latency_ms=stream_ms,
                prompt_tokens=in_tok,
                completion_tokens=out_tok,
                cost_micro_usd=settled_cost.estimated_cost_micro_usd,
                metadata_redacted={
                    "source": "gateway_v1",
                    "stream": True,
                    "strategy": policy.strategy.value,
                },
            )
            session.add(gw_stream_req)
            await session.flush()
            att_stream = RequestAttempt(
                gateway_request_id=gw_stream_req.id,
                model_id=used_model_row.id if used_model_row else None,
                attempt_number=1,
                provider_slug=selected.provider,
                model_key=selected.model,
                outcome="success",
                http_status=200,
                latency_ms=stream_ms,
                is_retry=False,
                is_fallback=False,
            )
            session.add(att_stream)
            await session.flush()
            session.add(
                UsageRecord(
                    gateway_request_id=gw_stream_req.id,
                    organization_id=api_key.organization_id,
                    user_id=api_key.created_by_user_id,
                    api_key_id=api_key.id,
                    model_id=used_model_row.id if used_model_row else None,
                    prompt_tokens=in_tok,
                    completion_tokens=out_tok,
                    total_tokens=in_tok + out_tok,
                    cost_micro_usd=settled_cost.estimated_cost_micro_usd,
                    pricing_version=settled_cost.pricing_version,
                    provider_attempt_id=att_stream.id,
                    provider_slug=selected.provider,
                    model_key=selected.model,
                    request_duration_ms=stream_ms,
                )
            )
            await session.commit()

        return StreamingResponse(
            _sse_with_settle(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
                "X-Request-Id": req_id,
            },
        )

    try:
        result = await gateway.execute_with_policy(
            request=provider_req,
            policy=policy,
            context=RoutingContext(
                organization_id=api_key.organization_id,
                estimated_prompt_tokens=est_input_tokens,
            ),
            request_id=req_id,
            idempotency_key=idempotency_key,
        )
    except AllProvidersFailedError as exc:
        await budget_service.release(handle=handle)
        failed_gw_req = Request(
            request_id=req_id,
            organization_id=api_key.organization_id,
            user_id=api_key.created_by_user_id,
            api_key_id=api_key.id,
            requested_model=payload.model,
            status="failed",
            http_status=503,
            fallback_used=any(a.is_fallback for a in exc.attempts),
            attempt_count=len(exc.attempts),
            latency_ms=sum(a.latency_ms for a in exc.attempts),
            error_code="all_providers_failed",
            metadata_redacted={"source": "gateway_v1", "strategy": policy.strategy.value},
        )
        session.add(failed_gw_req)
        await session.flush()
        for att in exc.attempts:
            matched_model = model_lookup.get((att.provider, att.model))
            session.add(
                RequestAttempt(
                    gateway_request_id=failed_gw_req.id,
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

    used_model = model_lookup.get((result.selected_provider, result.selected_model))
    prompt_toks = result.response.usage.prompt_tokens if result.response.usage else est_input_tokens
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
        organization_id=api_key.organization_id,
        user_id=api_key.created_by_user_id,
        api_key_id=api_key.id,
        requested_model=payload.model,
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
        metadata_redacted={"source": "gateway_v1", "strategy": policy.strategy.value},
    )
    session.add(gw_req)
    await session.flush()

    final_attempt_id: uuid.UUID | None = None
    for att in result.attempts:
        matched_model = model_lookup.get((att.provider, att.model))
        att_row = RequestAttempt(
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
        session.add(att_row)
        await session.flush()
        if att.outcome == "success":
            final_attempt_id = att_row.id

    session.add(
        UsageRecord(
            gateway_request_id=gw_req.id,
            organization_id=api_key.organization_id,
            user_id=api_key.created_by_user_id,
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

    out = ChatCompletionResponse.from_provider_response(
        request_id=result.request_id,
        response=result.response,
        estimated_cost_micro_usd=cost.estimated_cost_micro_usd,
        fallback_used=result.fallback_count > 0,
        attempt_count=result.attempt_count,
    )

    if idempotency_key and idempotency_key.strip():
        await idempotency_store.set(
            organization_id=org_id_str,
            key=idempotency_key,
            payload=out.model_dump(),
        )

    rpm_key = rate_limiter.build_key("api_key", str(api_key.id), "rpm")
    tpm_key = rate_limiter.build_key("api_key", str(api_key.id), "tpm")
    for hdr_k, hdr_v in rl_result.to_headers(rpm_key=rpm_key, tpm_key=tpm_key).items():
        response.headers[hdr_k] = hdr_v
    response.headers["X-ModelMesh-Provider"] = result.selected_provider
    response.headers["X-ModelMesh-Model"] = result.selected_model
    response.headers["X-ModelMesh-Fallback"] = "true" if result.fallback_count > 0 else "false"
    response.headers["X-ModelMesh-Attempts"] = str(result.attempt_count)
    return out
