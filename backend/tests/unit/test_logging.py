"""Unit tests for structured JSON logging and secret redaction."""

from __future__ import annotations

import json
import logging

from modelmesh.core.logging import (
    REDACTED,
    JsonLogFormatter,
    redact_string,
    redact_value,
    set_request_id,
)


def test_redact_string_masks_dsn_bearer_and_api_keys() -> None:
    raw = (
        "Connecting to postgresql+asyncpg://mm:supersecret@db:5432/mm "
        "with Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.abc.def "
        "and key mm_live_ab12cd34_verysecretvalue999"
    )
    sanitized = redact_string(raw)
    assert "supersecret" not in sanitized
    assert "eyJhbGciOiJIUzI1NiJ9" not in sanitized
    assert "verysecretvalue999" not in sanitized
    assert "mm_live_ab12cd34_[REDACTED]" in sanitized
    assert sanitized.count(REDACTED) == 3


def test_redact_value_recursively_masks_sensitive_keys() -> None:
    payload = {
        "user": "alice",
        "headers": {"Authorization": "Bearer topsecret", "X-API-Key": "mm_live_x_secret"},
        "nested": [{"password": "pw", "safe": "ok"}],
    }
    redacted = redact_value(payload)
    assert redacted["user"] == "alice"
    assert redacted["headers"]["Authorization"] == REDACTED
    assert redacted["headers"]["X-API-Key"] == REDACTED
    assert redacted["nested"][0]["password"] == REDACTED
    assert redacted["nested"][0]["safe"] == "ok"


def test_json_formatter_includes_request_id_and_redacts_extras() -> None:
    formatter = JsonLogFormatter()
    set_request_id("req_test_123456")
    try:
        record = logging.LogRecord(
            name="modelmesh.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="Test event with Bearer abcdef123",
            args=(),
            exc_info=None,
        )
        record.api_key = "should-never-appear"
        record.status_code = 200
        rendered = json.loads(formatter.format(record))
    finally:
        set_request_id(None)

    assert rendered["request_id"] == "req_test_123456"
    assert rendered["api_key"] == REDACTED
    assert rendered["status_code"] == 200
    assert "abcdef123" not in rendered["message"]
