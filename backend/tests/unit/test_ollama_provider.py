"""Contract-style unit tests for the local OllamaProvider HTTPX adapter."""

from __future__ import annotations

import httpx
import pytest

from modelmesh.providers.base import ProviderConfig
from modelmesh.providers.exceptions import (
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from modelmesh.providers.ollama import OllamaProvider
from modelmesh.providers.schemas import ChatMessage, ProviderRequest

_REQ = ProviderRequest(
    model="llama3.2",
    messages=[ChatMessage(role="user", content="Hello Ollama")],
    max_tokens=32,
)


def _client(handler: object) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.MockTransport(handler),  # type: ignore[arg-type]
        follow_redirects=False,
    )


async def test_ollama_success_and_usage_normalization() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": []})
        return httpx.Response(
            200,
            json={
                "model": "llama3.2",
                "message": {"role": "assistant", "content": "Hello from Ollama!"},
                "done_reason": "stop",
                "prompt_eval_count": 8,
                "eval_count": 4,
            },
        )

    provider = OllamaProvider(
        ProviderConfig(base_url="http://localhost:11434"),
        client=_client(handler),
    )
    resp = await provider.chat_completion(_REQ)
    assert resp.provider == "ollama"
    assert resp.content == "Hello from Ollama!"
    assert resp.usage is not None
    assert resp.usage.total_tokens == 12
    assert (await provider.health_check()).healthy is True


async def test_ollama_errors_normalized() -> None:
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=request)

    with pytest.raises(ProviderTimeoutError):
        await OllamaProvider(
            ProviderConfig(base_url="http://localhost:11434"),
            client=_client(timeout_handler),
        ).chat_completion(_REQ)

    def err_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "model loading"})

    with pytest.raises(ProviderUnavailableError):
        await OllamaProvider(
            ProviderConfig(base_url="http://localhost:11434"),
            client=_client(err_handler),
        ).chat_completion(_REQ)

    def malformed_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"unexpected": True})

    with pytest.raises(ProviderResponseError):
        await OllamaProvider(
            ProviderConfig(base_url="http://localhost:11434"),
            client=_client(malformed_handler),
        ).chat_completion(_REQ)
