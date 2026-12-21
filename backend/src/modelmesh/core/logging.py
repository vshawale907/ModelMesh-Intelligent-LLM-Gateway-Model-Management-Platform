"""Structured logging setup with request ID propagation and secret redaction."""

from __future__ import annotations

import json
import logging
import re
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from modelmesh.core.config import LogFormat

REDACTED = "[REDACTED]"

_request_id_ctx: ContextVar[str | None] = ContextVar("request_id", default=None)

_SENSITIVE_KEY_PARTS = (
    "authorization",
    "x-api-key",
    "api_key",
    "apikey",
    "password",
    "passwd",
    "secret",
    "token",
    "cookie",
    "set-cookie",
    "proxy-authorization",
    "private_key",
    "credential",
)

_DSN_PASSWORD_RE = re.compile(r"([a-zA-Z][a-zA-Z0-9+.-]*://[^:/@\s]+:)([^@\s]+)(@)")
_BEARER_RE = re.compile(r"(?i)(bearer\s+)[a-zA-Z0-9._\-]+")
_API_KEY_RE = re.compile(r"\b(mm_(?:live|test)_[a-zA-Z0-9]+_)[a-zA-Z0-9_\-]+\b")


def get_request_id() -> str | None:
    """Return the active correlation request ID for the current async context."""
    return _request_id_ctx.get()


def set_request_id(request_id: str | None) -> None:
    """Set the correlation request ID for the current async context."""
    _request_id_ctx.set(request_id)


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return any(part in lowered for part in _SENSITIVE_KEY_PARTS)


def redact_string(value: str) -> str:
    """Redact common bearer tokens, DSN passwords, and ModelMesh API keys in text."""
    sanitized = _DSN_PASSWORD_RE.sub(rf"\1{REDACTED}\3", value)
    sanitized = _BEARER_RE.sub(rf"\1{REDACTED}", sanitized)
    sanitized = _API_KEY_RE.sub(rf"\1{REDACTED}", sanitized)
    return sanitized


def redact_value(value: Any, *, key: str | None = None) -> Any:
    """Recursively redact sensitive keys and credential patterns from log payloads."""
    if key is not None and _is_sensitive_key(key):
        return REDACTED
    if isinstance(value, dict):
        return {str(k): redact_value(v, key=str(k)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_value(item) for item in value]
    if isinstance(value, str):
        return redact_string(value)
    return value


_STANDARD_LOG_ATTRS = frozenset(logging.LogRecord("", 0, "", 0, "", (), None).__dict__.keys())


class RequestContextFilter(logging.Filter):
    """Attach the active request_id to every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "request_id"):
            record.request_id = get_request_id() or "-"
        return True


class JsonLogFormatter(logging.Formatter):
    """Render structured, redacted single-line JSON log events."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_string(record.getMessage()),
            "request_id": getattr(record, "request_id", None) or get_request_id() or "-",
        }

        for attr, val in record.__dict__.items():
            if attr in _STANDARD_LOG_ATTRS or attr in {"message", "asctime", "request_id"}:
                continue
            payload[attr] = redact_value(val, key=attr)

        if record.exc_info:
            payload["exception"] = redact_string(self.formatException(record.exc_info))

        return json.dumps(payload, default=str, ensure_ascii=False)


class ConsoleLogFormatter(logging.Formatter):
    """Human-readable redacted formatter for local development."""

    def format(self, record: logging.LogRecord) -> str:
        req_id = getattr(record, "request_id", None) or get_request_id() or "-"
        ts = datetime.fromtimestamp(record.created, tz=UTC).strftime("%Y-%m-%d %H:%M:%S")
        msg = redact_string(record.getMessage())
        base = f"{ts} | {record.levelname:<8} | req={req_id} | {record.name} | {msg}"
        if record.exc_info:
            base = f"{base}\n{redact_string(self.formatException(record.exc_info))}"
        return base


def configure_logging(*, level: str = "INFO", log_format: LogFormat = LogFormat.JSON) -> None:
    """Configure root Python logging with redaction and request context."""
    root = logging.getLogger()
    root.setLevel(level.upper())

    handler = logging.StreamHandler(stream=sys.stdout)
    handler.addFilter(RequestContextFilter())
    if log_format == LogFormat.CONSOLE:
        handler.setFormatter(ConsoleLogFormatter())
    else:
        handler.setFormatter(JsonLogFormatter())

    root.handlers.clear()
    root.addHandler(handler)

    # Prevent duplicate verbose uvicorn access logs when middleware emits structured logs.
    logging.getLogger("uvicorn.access").propagate = False
    logging.getLogger("uvicorn.error").propagate = True
