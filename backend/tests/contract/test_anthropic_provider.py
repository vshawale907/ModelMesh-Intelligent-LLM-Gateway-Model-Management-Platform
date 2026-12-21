"""Contract tests for the Anthropic Messages API async HTTPX adapter."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from modelmesh.providers.anthropic import AnthropicProvider
from modelmesh.providers.base import ProviderConfig
from modelmesh.providers.exceptions import (
    ProviderAuthenticationError,
    ProviderConfigurationError,
    ProviderRateLimitError,
    ProviderResponseError,
    ProviderTimeoutError,
)
from modelmesh.providers.schemas import ChatMessage, ProviderRequest

_REQ = ProviderRequest(
    model="claude-3-5-haiku-latest",
    messages=[
        ChatMessage(role="system", content="Be brief."),
        ChatMessage(role="user", content="Say hi."),
    ],
    temperature=0.5,
    max_tokens=64,
)


def _client(handler: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=False)


async def test_anthropic_success_system_mapping_and_headers() -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": []})
        captured["headers"] = dict(request.headers)
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "id": "msg_123",
                "model": "claude-3-5-haiku-20241022",
                "content": [{"type": "text", "text": "Hello from Anthropic!"}],
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 9, "output_tokens": 4},
            },
        )

    provider = AnthropicProvider(
        ProviderConfig(base_url="https://api.anthropic.com/v1", api_key=SecretStr("ant-key-1")),
        client=_client(handler),
    )
    resp = await provider.chat_completion(_REQ)

    assert resp.provider == "anthropic"
    assert resp.content == "Hello from Anthropic!"
    assert resp.finish_reason == "stop"
    assert resp.usage is not None
    assert resp.usage.total_tokens == 13
    assert captured["headers"]["x-api-key"] == "ant-key-1"
    assert captured["headers"]["anthropic-version"] == "2023-06-01"
    assert captured["body"]["system"] == "Be brief."
    assert (await provider.health_check()).healthy is True


async def test_anthropic_error_normalization_and_missing_credentials() -> None:
    missing = AnthropicProvider(ProviderConfig(base_url="https://api.anthropic.com/v1"))
    try:
        with pytest.raises(ProviderConfigurationError):
            await missing.chat_completion(_REQ)
        assert (await missing.health_check()).detail == "missing_credentials"
    finally:
        await missing.aclose()

    def rate_limit(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"Retry-After": "9"}, json={"error": "secret-leak"})

    with pytest.raises(ProviderRateLimitError) as rl:
        await AnthropicProvider(
            ProviderConfig(base_url="https://api.anthropic.com/v1", api_key=SecretStr("k")),
            client=_client(rate_limit),
        ).chat_completion(_REQ)
    assert rl.value.retry_after_seconds == 9
    assert "secret-leak" not in rl.value.message

    def auth_err(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "bad key"})

    with pytest.raises(ProviderAuthenticationError):
        await AnthropicProvider(
            ProviderConfig(base_url="https://api.anthropic.com/v1", api_key=SecretStr("k")),
            client=_client(auth_err),
        ).chat_completion(_REQ)

    def timeout_err(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=req)

    with pytest.raises(ProviderTimeoutError):
        await AnthropicProvider(
            ProviderConfig(base_url="https://api.anthropic.com/v1", api_key=SecretStr("k")),
            client=_client(timeout_err),
        ).chat_completion(_REQ)

    def bad_json(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"content": []})

    with pytest.raises(ProviderResponseError):
        await AnthropicProvider(
            ProviderConfig(base_url="https://api.anthropic.com/v1", api_key=SecretStr("k")),
            client=_client(bad_json),
        ).chat_completion(_REQ)
