"""Contract tests for Gemini SSE and Ollama NDJSON streaming adapters."""

from __future__ import annotations

import json

import httpx
import pytest
from pydantic import SecretStr

from modelmesh.providers.base import ProviderConfig
from modelmesh.providers.exceptions import ProviderResponseError
from modelmesh.providers.gemini import GeminiProvider
from modelmesh.providers.ollama import OllamaProvider
from modelmesh.providers.schemas import ChatMessage, ProviderRequest


def _req(model: str) -> ProviderRequest:
    return ProviderRequest(model=model, messages=[ChatMessage(role="user", content="Hi")])


async def test_gemini_sse_streaming_uses_header_auth_and_parses_usage() -> None:
    ev1 = json.dumps(
        {
            "candidates": [{"content": {"parts": [{"text": "Gemini "}]}}],
            "modelVersion": "gemini-2.0-flash",
        }
    )
    ev2 = json.dumps(
        {
            "candidates": [{"content": {"parts": [{"text": "stream"}]}, "finishReason": "STOP"}],
            "usageMetadata": {
                "promptTokenCount": 5,
                "candidatesTokenCount": 2,
                "totalTokenCount": 7,
            },
        }
    )
    body = f"data: {ev1}\n\ndata: {ev2}\n\n"

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["x-goog-api-key"] == "gem-test-key"
        assert "key=" not in str(request.url)
        assert "streamGenerateContent?alt=sse" in str(request.url)
        return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = GeminiProvider(
            ProviderConfig(
                base_url="https://generativelanguage.googleapis.com/v1beta",
                api_key=SecretStr("gem-test-key"),
            ),
            client=client,
        )
        assert adapter.capabilities.streaming is True
        chunks = [c async for c in adapter.stream_chat_completion(_req("gemini-2.0-flash"))]

    assert "".join(c.delta_content for c in chunks) == "Gemini stream"
    assert chunks[-1].finish_reason == "stop"
    assert chunks[-1].usage is not None
    assert chunks[-1].usage.total_tokens == 7


async def test_gemini_sse_invalid_json_raises_provider_response_error() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="data: {bad\n\n")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = GeminiProvider(
            ProviderConfig(
                base_url="https://generativelanguage.googleapis.com/v1beta",
                api_key=SecretStr("gem-test-key"),
            ),
            client=client,
        )
        with pytest.raises(ProviderResponseError):
            async for _ in adapter.stream_chat_completion(_req("gemini-2.0-flash")):
                pass


async def test_ollama_ndjson_streaming_parses_deltas_and_final_usage() -> None:
    l1 = json.dumps({"model": "llama3.2", "message": {"content": "Local "}, "done": False})
    l2 = json.dumps(
        {
            "model": "llama3.2",
            "message": {"content": "reply"},
            "done": True,
            "done_reason": "stop",
            "prompt_eval_count": 8,
            "eval_count": 3,
        }
    )
    body = f"{l1}\n{l2}\n"

    def handler(request: httpx.Request) -> httpx.Response:
        assert json.loads(request.content)["stream"] is True
        return httpx.Response(200, text=body, headers={"content-type": "application/x-ndjson"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = OllamaProvider(
            ProviderConfig(base_url="http://localhost:11434"),
            client=client,
        )
        assert adapter.capabilities.streaming is True
        chunks = [c async for c in adapter.stream_chat_completion(_req("llama3.2"))]

    assert "".join(c.delta_content for c in chunks) == "Local reply"
    assert chunks[-1].finish_reason == "stop"
    assert chunks[-1].usage is not None
    assert chunks[-1].usage.prompt_tokens == 8
    assert chunks[-1].usage.completion_tokens == 3
    assert chunks[-1].usage.total_tokens == 11


async def test_ollama_ndjson_invalid_json_raises_provider_response_error() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="{not-json\n")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = OllamaProvider(
            ProviderConfig(base_url="http://localhost:11434"),
            client=client,
        )
        with pytest.raises(ProviderResponseError):
            async for _ in adapter.stream_chat_completion(_req("llama3.2")):
                pass
