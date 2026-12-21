"""Top-level API v1 router aggregator."""

from __future__ import annotations

from fastapi import APIRouter

from modelmesh.api.v1.health import router as health_router

api_v1_router = APIRouter()
api_v1_router.include_router(health_router)
