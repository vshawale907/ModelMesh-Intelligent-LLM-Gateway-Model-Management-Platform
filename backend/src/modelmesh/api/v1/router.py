"""Top-level API v1 router aggregator."""

from __future__ import annotations

from fastapi import APIRouter

from modelmesh.api.v1.api_keys import router as api_keys_router
from modelmesh.api.v1.audit import router as audit_router
from modelmesh.api.v1.auth import router as auth_router
from modelmesh.api.v1.benchmarks import router as benchmarks_router
from modelmesh.api.v1.budgets import router as budgets_router
from modelmesh.api.v1.catalog import router as catalog_router
from modelmesh.api.v1.health import router as health_router
from modelmesh.api.v1.logs import router as logs_router
from modelmesh.api.v1.organizations import router as organizations_router
from modelmesh.api.v1.playground import router as playground_router
from modelmesh.api.v1.routing import router as routing_router
from modelmesh.api.v1.usage import router as usage_router

api_v1_router = APIRouter()
api_v1_router.include_router(health_router)
api_v1_router.include_router(auth_router)
api_v1_router.include_router(organizations_router)
api_v1_router.include_router(api_keys_router)
api_v1_router.include_router(audit_router)
api_v1_router.include_router(catalog_router)
api_v1_router.include_router(routing_router)
api_v1_router.include_router(budgets_router)
api_v1_router.include_router(usage_router)
api_v1_router.include_router(logs_router)
api_v1_router.include_router(playground_router)
api_v1_router.include_router(benchmarks_router)
