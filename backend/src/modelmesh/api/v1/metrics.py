"""Prometheus metrics exposition endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Response

from modelmesh.core.telemetry import render_prometheus_metrics

router = APIRouter(tags=["observability"])


@router.get("/metrics", include_in_schema=False)
async def prometheus_metrics() -> Response:
    """Expose ModelMesh Prometheus metrics for scraping."""
    payload, content_type = render_prometheus_metrics()
    return Response(content=payload, media_type=content_type)
