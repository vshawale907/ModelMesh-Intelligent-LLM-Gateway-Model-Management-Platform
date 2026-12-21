"""Unit tests for OpenAI-compatible /v1 chat completion schemas."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from modelmesh.modules.gateway.schemas import (
    ChatCompletionRequest,
    ChatCompletionResponse,
)
from modelmesh.providers.schemas import ProviderResponse, TokenUsage


def test_chat_completion_request_normalizes_stop_and_validates_bounds() -> None:
    req = ChatCompletionRequest(
        model="  auto  ",
        messages=[{"role": "user", "content": "Hello"}],
        stop="END",
        temperature=0.5,
        max_tokens=128,
    )
    assert req.model == "auto"
    assert req.to_stop_list() == ["END"]

    with pytest.raises(ValidationError):
        ChatCompletionRequest(model="", messages=[{"role": "user", "content": "Hi"}])

    with pytest.raises(ValidationError):
        ChatCompletionRequest(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": "Hi"}],
            stop=["a", "b", "c", "d", "e", "f", "g", "h", "i"],
        )


def test_chat_completion_response_maps_provider_response() -> None:
    provider_resp = ProviderResponse(
        provider="gemini",
        model="gemini-2.0-flash",
        content="Hi there!",
        finish_reason="stop",
        usage=TokenUsage(prompt_tokens=4, completion_tokens=3, total_tokens=7),
        latency_ms=85,
    )
    out = ChatCompletionResponse.from_provider_response(
        request_id="req_abc123",
        response=provider_resp,
        estimated_cost_micro_usd=16,
        fallback_used=True,
        attempt_count=2,
    )
    assert out.id == "req_abc123"
    assert out.object == "chat.completion"
    assert out.choices[0].message.content == "Hi there!"
    assert out.usage is not None
    assert out.usage.total_tokens == 7
    assert out.fallback_used is True
    assert out.attempt_count == 2
