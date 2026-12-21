"""Shared contract tests verifying Mock, OpenAI, and Gemini implement BaseProvider uniformly."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from modelmesh.providers.base import BaseProvider, ProviderConfig
from modelmesh.providers.exceptions import (
    ProviderAuthenticationError,
    ProviderBadRequestError,
    ProviderConfigurationError,
    ProviderRateLimitError,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from modelmesh.providers.gemini import GeminiProvider
from modelmesh.providers.mock import MockProvider, MockScenario
from modelmesh.providers.openai import OpenAIProvider
from modelmesh.providers.schemas import ChatMessage, ProviderRequest

_SAMPLE_REQUEST = ProviderRequest(
    model="test-model",
    messages=[
        ChatMessage(role="system", content="You are concise."),
        ChatMessage(role="user", content="Say hello."),
    ],
    temperature=0.2,
    max_tokens=64,
)

_FAKE_SECRET = "sk-super-secret-upstream-key-should-never-leak"


def _make_mock_transport(
    handler: Any,
) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=False)


def _openai_success_body() -> dict[str, Any]:
    return {
        "id": "chatcmpl-123",
        "model": "gpt-4o-mini",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": "Hello from OpenAI!"},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 12, "completion_tokens": 5, "total_tokens": 17},
    }


def _gemini_success_body() -> dict[str, Any]:
    return {
        "modelVersion": "gemini-2.0-flash",
        "candidates": [
            {
                "content": {"parts": [{"text": "Hello from Gemini!"}]},
                "finishReason": "STOP",
            }
        ],
        "usageMetadata": {
            "promptTokenCount": 12,
            "candidatesTokenCount": 5,
            "totalTokenCount": 17,
        },
    }


def _build_contract_provider(name: str, scenario: str) -> BaseProvider:
    if name == "mock":
        mapping = {
            "success": MockScenario.SUCCESS,
            "timeout": MockScenario.TIMEOUT,
            "rate_limit": MockScenario.RATE_LIMIT,
            "server_error": MockScenario.SERVER_ERROR,
            "auth_error": MockScenario.AUTH_ERROR,
            "malformed": MockScenario.MALFORMED,
        }
        return MockProvider(scenario=mapping[scenario], response_text="Hello from Mock!")

    def handler(request: httpx.Request) -> httpx.Response:
        if scenario == "timeout":
            raise httpx.ReadTimeout("upstream timed out", request=request)
        if scenario == "rate_limit":
            return httpx.Response(
                429,
                headers={"Retry-After": "12"},
                json={"error": f"rate limited; key={_FAKE_SECRET}"},
            )
        if scenario == "server_error":
            return httpx.Response(500, json={"error": f"internal boom {_FAKE_SECRET}"})
        if scenario == "auth_error":
            return httpx.Response(401, json={"error": f"invalid key {_FAKE_SECRET}"})
        if scenario == "malformed":
            return httpx.Response(200, text="not-valid-json{{{")
        if name == "openai":
            return httpx.Response(200, json=_openai_success_body())
        return httpx.Response(200, json=_gemini_success_body())

    client = _make_mock_transport(handler)
    if name == "openai":
        return OpenAIProvider(
            ProviderConfig(
                base_url="https://api.openai.com/v1",
                api_key=SecretStr(_FAKE_SECRET),
            ),
            client=client,
        )
    return GeminiProvider(
        ProviderConfig(
            base_url="https://generativelanguage.googleapis.com/v1beta",
            api_key=SecretStr(_FAKE_SECRET),
        ),
        client=client,
    )


@pytest.mark.parametrize("provider_name", ["mock", "openai", "gemini"])
async def test_contract_success_and_token_normalization(provider_name: str) -> None:
    provider = _build_contract_provider(provider_name, "success")
    resp = await provider.chat_completion(_SAMPLE_REQUEST)

    assert resp.provider == provider_name
    assert resp.content.startswith("Hello from ")
    assert resp.finish_reason == "stop"
    assert resp.usage is not None
    assert resp.usage.total_tokens == resp.usage.prompt_tokens + resp.usage.completion_tokens
    assert resp.latency_ms >= 0


@pytest.mark.parametrize("provider_name", ["mock", "openai", "gemini"])
async def test_contract_timeout_normalized(provider_name: str) -> None:
    provider = _build_contract_provider(provider_name, "timeout")
    with pytest.raises(ProviderTimeoutError) as exc_info:
        await provider.chat_completion(_SAMPLE_REQUEST)
    assert exc_info.value.retryable is True
    assert exc_info.value.http_status == 504
    assert exc_info.value.provider == provider_name


@pytest.mark.parametrize("provider_name", ["mock", "openai", "gemini"])
async def test_contract_rate_limit_normalized_without_leaking_secret(provider_name: str) -> None:
    provider = _build_contract_provider(provider_name, "rate_limit")
    with pytest.raises(ProviderRateLimitError) as exc_info:
        await provider.chat_completion(_SAMPLE_REQUEST)
    assert exc_info.value.retryable is True
    assert exc_info.value.upstream_status == 429
    assert exc_info.value.retry_after_seconds is not None
    assert _FAKE_SECRET not in exc_info.value.message


@pytest.mark.parametrize("provider_name", ["mock", "openai", "gemini"])
async def test_contract_server_error_normalized_without_leaking_secret(provider_name: str) -> None:
    provider = _build_contract_provider(provider_name, "server_error")
    with pytest.raises(ProviderUnavailableError) as exc_info:
        await provider.chat_completion(_SAMPLE_REQUEST)
    assert exc_info.value.retryable is True
    assert exc_info.value.upstream_status == 500
    assert _FAKE_SECRET not in exc_info.value.message


@pytest.mark.parametrize("provider_name", ["mock", "openai", "gemini"])
async def test_contract_auth_error_normalized_without_leaking_secret(provider_name: str) -> None:
    provider = _build_contract_provider(provider_name, "auth_error")
    with pytest.raises(ProviderAuthenticationError) as exc_info:
        await provider.chat_completion(_SAMPLE_REQUEST)
    assert exc_info.value.retryable is False
    assert _FAKE_SECRET not in exc_info.value.message


@pytest.mark.parametrize("provider_name", ["mock", "openai", "gemini"])
async def test_contract_malformed_response_normalized(provider_name: str) -> None:
    provider = _build_contract_provider(provider_name, "malformed")
    with pytest.raises(ProviderResponseError) as exc_info:
        await provider.chat_completion(_SAMPLE_REQUEST)
    assert exc_info.value.retryable is False


@pytest.mark.parametrize(
    "provider_cls,base_url",
    [
        (OpenAIProvider, "https://api.openai.com/v1"),
        (GeminiProvider, "https://generativelanguage.googleapis.com/v1beta"),
    ],
)
async def test_missing_api_credentials_raises_config_error_and_unhealthy(
    provider_cls: type[OpenAIProvider] | type[GeminiProvider],
    base_url: str,
) -> None:
    provider = provider_cls(ProviderConfig(base_url=base_url, api_key=None))
    try:
        with pytest.raises(ProviderConfigurationError):
            await provider.chat_completion(_SAMPLE_REQUEST)
        health = await provider.health_check()
        assert health.healthy is False
        assert health.detail == "missing_credentials"
    finally:
        await provider.aclose()


async def test_gemini_uses_header_auth_never_query_string_and_maps_system_instruction() -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["headers"] = dict(request.headers)
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(200, json=_gemini_success_body())

    provider = GeminiProvider(
        ProviderConfig(
            base_url="https://generativelanguage.googleapis.com/v1beta",
            api_key=SecretStr(_FAKE_SECRET),
        ),
        client=_make_mock_transport(handler),
    )
    await provider.chat_completion(_SAMPLE_REQUEST)

    assert _FAKE_SECRET not in captured["url"]
    assert "key=" not in captured["url"]
    assert captured["headers"]["x-goog-api-key"] == _FAKE_SECRET
    assert captured["body"]["systemInstruction"]["parts"] == [{"text": "You are concise."}]


async def test_openai_and_gemini_handle_missing_usage_and_bad_request() -> None:
    def openai_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": []})
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "no usage"}, "finish_reason": "stop"}]},
        )

    openai = OpenAIProvider(
        ProviderConfig(base_url="https://api.openai.com/v1", api_key=SecretStr("k")),
        client=_make_mock_transport(openai_handler),
    )
    resp = await openai.chat_completion(_SAMPLE_REQUEST)
    assert resp.usage is None
    assert (await openai.health_check()).healthy is True

    def bad_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": "bad model"})

    gemini_bad = GeminiProvider(
        ProviderConfig(
            base_url="https://generativelanguage.googleapis.com/v1beta",
            api_key=SecretStr("k"),
        ),
        client=_make_mock_transport(bad_handler),
    )
    with pytest.raises(ProviderBadRequestError):
        await gemini_bad.chat_completion(_SAMPLE_REQUEST)


async def test_mock_provider_scenario_queue_and_timeout_latency() -> None:
    mock = MockProvider(
        scenarios=[MockScenario.RATE_LIMIT, MockScenario.SUCCESS],
        response_text="recovered",
    )
    with pytest.raises(ProviderRateLimitError):
        await mock.chat_completion(_SAMPLE_REQUEST)
    ok = await mock.chat_completion(_SAMPLE_REQUEST)
    assert ok.content == "recovered"
    assert mock.call_count == 2

    slow_mock = MockProvider(simulated_latency_seconds=0.2)
    req = _SAMPLE_REQUEST.model_copy(update={"timeout_seconds": 0.05})
    with pytest.raises(ProviderTimeoutError):
        await slow_mock.chat_completion(req)
