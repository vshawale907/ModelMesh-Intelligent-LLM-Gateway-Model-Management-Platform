"""Top-level API v1 router aggregator."""

from __future__ import annotations

from fastapi import APIRouter

from modelmesh.api.v1.api_keys import router as api_keys_router
from modelmesh.api.v1.audit import router as audit_router
from modelmesh.api.v1.auth import router as auth_router
from modelmesh.api.v1.health import router as health_router
from modelmesh.api.v1.organizations import router as organizations_router

api_v1_router = APIRouter()
api_v1_router.include_router(health_router)
api_v1_router.include_router(auth_router)
api_v1_router.include_router(organizations_router)
api_v1_router.include_router(api_keys_router)
api_v1_router.include_router(audit_router)
