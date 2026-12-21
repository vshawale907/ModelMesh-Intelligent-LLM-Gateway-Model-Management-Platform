"""Centralized, secret-safe exception handlers producing consistent error envelopes."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from modelmesh.core.exceptions import ModelMeshError
from modelmesh.core.logging import get_request_id

logger = logging.getLogger(__name__)


def build_error_payload(
    *,
    code: str,
    message: str,
    request_id: str | None = None,
    details: dict[str, Any] | None = None,
    retry_after_seconds: int | None = None,
) -> dict[str, Any]:
    """Construct the standard ModelMesh safe error response envelope."""
    error_body: dict[str, Any] = {
        "code": code,
        "message": message,
        "request_id": request_id or get_request_id() or "-",
        "details": details or {},
    }
    if retry_after_seconds is not None:
        error_body["retry_after_seconds"] = retry_after_seconds
    return {"error": error_body}


def _resolve_request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", None) or get_request_id() or "-")


def register_exception_handlers(app: FastAPI) -> None:
    """Attach safe exception handlers for domain, validation, HTTP, and unexpected errors."""

    @app.exception_handler(ModelMeshError)
    async def handle_domain_error(request: Request, exc: ModelMeshError) -> JSONResponse:
        req_id = _resolve_request_id(request)
        headers: dict[str, str] = {"X-Request-Id": req_id}
        if exc.retry_after_seconds is not None:
            headers["Retry-After"] = str(exc.retry_after_seconds)
        logger.warning(
            "Domain error handled",
            extra={
                "error_code": exc.code,
                "http_status": exc.http_status,
                "path": request.url.path,
            },
        )
        return JSONResponse(
            status_code=exc.http_status,
            content=build_error_payload(
                code=exc.code,
                message=exc.message,
                request_id=req_id,
                details=exc.details,
                retry_after_seconds=exc.retry_after_seconds,
            ),
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        req_id = _resolve_request_id(request)
        sanitized_errors = [
            {
                "loc": list(err.get("loc", ())),
                "msg": str(err.get("msg", "Invalid value.")),
                "type": str(err.get("type", "value_error")),
            }
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content=build_error_payload(
                code="request_validation_error",
                message="Request validation failed.",
                request_id=req_id,
                details={"errors": sanitized_errors},
            ),
            headers={"X-Request-Id": req_id},
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        request: Request,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        req_id = _resolve_request_id(request)
        code = "resource_not_found" if exc.status_code == 404 else "http_error"
        message = exc.detail if isinstance(exc.detail, str) else "HTTP request failed."
        headers = {"X-Request-Id": req_id}
        if exc.headers:
            headers.update(dict(exc.headers))
        return JSONResponse(
            status_code=exc.status_code,
            content=build_error_payload(
                code=code,
                message=message,
                request_id=req_id,
            ),
            headers=headers,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        req_id = _resolve_request_id(request)
        logger.exception(
            "Unhandled server exception",
            extra={"path": request.url.path, "error_type": type(exc).__name__},
        )
        return JSONResponse(
            status_code=500,
            content=build_error_payload(
                code="internal_error",
                message="An unexpected internal error occurred.",
                request_id=req_id,
            ),
            headers={"X-Request-Id": req_id},
        )
