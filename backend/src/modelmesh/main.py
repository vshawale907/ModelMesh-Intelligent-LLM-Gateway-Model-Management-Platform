"""FastAPI application factory and lifespan lifecycle management."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from modelmesh import __version__
from modelmesh.api.errors import register_exception_handlers
from modelmesh.api.middleware import RequestIDMiddleware, SecurityHeadersMiddleware
from modelmesh.api.v1.chat import router as gateway_v1_router
from modelmesh.api.v1.health import router as health_router
from modelmesh.api.v1.metrics import router as metrics_router
from modelmesh.api.v1.router import api_v1_router
from modelmesh.core.config import Settings, get_settings
from modelmesh.core.logging import configure_logging
from modelmesh.db.session import DatabaseManager
from modelmesh.modules.resilience.circuit_breaker import CircuitBreakerRegistry
from modelmesh.modules.resilience.coordinator import ResilienceCoordinator
from modelmesh.modules.resilience.metrics import RoutingMetricsRecorder
from modelmesh.modules.resilience.redis_circuit_breaker import RedisCircuitBreakerStore
from modelmesh.modules.routing.health import ModelHealthTracker
from modelmesh.modules.routing.redis_health import RedisModelHealthTracker
from modelmesh.providers.registry import ProviderRegistry, build_default_provider_registry
from modelmesh.redis.client import RedisManager

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    *,
    db_manager: DatabaseManager | None = None,
    redis_manager: RedisManager | None = None,
    provider_registry: ProviderRegistry | None = None,
) -> FastAPI:
    """Create and configure a FastAPI application instance."""
    resolved_settings = settings or get_settings()
    configure_logging(
        level=resolved_settings.log_level,
        log_format=resolved_settings.log_format,
    )

    owns_db = db_manager is None
    owns_redis = redis_manager is None
    owns_providers = provider_registry is None
    resolved_db = db_manager or DatabaseManager(resolved_settings)
    resolved_redis = redis_manager or RedisManager(resolved_settings)
    resolved_providers = provider_registry or build_default_provider_registry(resolved_settings)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "Starting ModelMesh API",
            extra={
                "app_env": resolved_settings.app_env.value,
                "version": __version__,
            },
        )
        if owns_redis:
            await resolved_redis.connect()
        if resolved_settings.distributed_resilience_backend == "redis":
            _app.state.resilience_coordinator = ResilienceCoordinator(
                memory_breakers=_app.state.circuit_breakers,
                memory_health=_app.state.health_tracker,
                redis_breakers=RedisCircuitBreakerStore(
                    resolved_redis.client,
                    resolved_redis.keys,
                ),
                redis_health=RedisModelHealthTracker(
                    resolved_redis.client,
                    resolved_redis.keys,
                ),
            )
            logger.info("Distributed Redis resilience backend enabled")
        try:
            yield
        finally:
            if owns_providers:
                await resolved_providers.aclose()
            if owns_redis:
                await resolved_redis.close()
            if owns_db:
                await resolved_db.dispose()
            logger.info("ModelMesh API shutdown complete")

    docs_enabled = not resolved_settings.is_production_like
    app = FastAPI(
        title=resolved_settings.app_name,
        version=__version__,
        debug=resolved_settings.app_debug,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
        lifespan=lifespan,
    )

    app.state.settings = resolved_settings
    app.state.db_manager = resolved_db
    app.state.redis_manager = resolved_redis
    app.state.provider_registry = resolved_providers
    app.state.circuit_breakers = CircuitBreakerRegistry()
    app.state.health_tracker = ModelHealthTracker()
    app.state.resilience_coordinator = ResilienceCoordinator(
        memory_breakers=app.state.circuit_breakers,
        memory_health=app.state.health_tracker,
    )
    app.state.routing_metrics = RoutingMetricsRecorder()

    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_allowed_origins,
        allow_credentials=resolved_settings.cors_allow_credentials,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-Id", "X-API-Key"],
        expose_headers=["X-Request-Id"],
    )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestIDMiddleware)

    register_exception_handlers(app)

    # Root health probes match Kubernetes/Compose conventions; /v1 hosts gateway; /api/v1 mgmt.
    app.include_router(health_router)
    app.include_router(metrics_router)
    app.include_router(gateway_v1_router)
    app.include_router(api_v1_router, prefix=resolved_settings.api_v1_prefix)

    return app


app = create_app()
