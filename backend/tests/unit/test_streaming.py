"""Contract tests for SSE streaming across Mock, OpenAI, Anthropic, and SSE framing."""

from __future__ import annotations

import json

import httpx
import pytest
from pydantic import SecretStr

from modelmesh.modules.gateway.streaming import stream_as_openai_sse
from modelmesh.providers.anthropic import AnthropicProvider
from modelmesh.providers.base import ProviderConfig
from modelmesh.providers.exceptions import ProviderRateLimitError, ProviderResponseError
from modelmesh.providers.mock import MockProvider, MockScenario
from modelmesh.providers.openai import OpenAIProvider
from modelmesh.providers.schemas import ChatMessage, ProviderRequest


def _sample_request(model: str) -> ProviderRequest:
    return ProviderRequest(
        model=model,
        messages=[ChatMessage(role="user", content="Say hello world")],
    )


async def test_mock_provider_streams_chunks_and_usage() -> None:
    provider = MockProvider(response_text="Hello streaming world")
    assert provider.capabilities.streaming is True
    chunks = [chunk async for chunk in provider.stream_chat_completion(_sample_request("mock-1"))]
    assert "".join(c.delta_content for c in chunks) == "Hello streaming world"
    assert chunks[-1].finish_reason == "stop"
    assert chunks[-1].usage is not None
    assert chunks[-1].usage.completion_tokens == 3


async def test_mock_provider_stream_propagates_errors() -> None:
    provider = MockProvider(scenario=MockScenario.RATE_LIMIT)
    with pytest.raises(ProviderRateLimitError):
        async for _ in provider.stream_chat_completion(_sample_request("mock-1")):
            pass


async def test_openai_sse_streaming_parses_deltas_and_done() -> None:
    chunk_1 = json.dumps(
        {"id": "cmpl-1", "model": "gpt-4o-mini", "choices": [{"delta": {"content": "Hi "}}]}
    )
    chunk_2 = json.dumps(
        {
            "id": "cmpl-1",
            "model": "gpt-4o-mini",
            "choices": [{"delta": {"content": "there"}, "finish_reason": "stop"}],
        }
    )
    sse_body = f"data: {chunk_1}\n\ndata: {chunk_2}\n\ndata: [DONE]\n\n"

    def handler(request: httpx.Request) -> httpx.Response:
        assert json.loads(request.content)["stream"] is True
        return httpx.Response(200, text=sse_body, headers={"content-type": "text/event-stream"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = OpenAIProvider(
            ProviderConfig(base_url="https://api.openai.com/v1", api_key=SecretStr("sk-test")),
            client=client,
        )
        chunks = [c async for c in adapter.stream_chat_completion(_sample_request("gpt-4o-mini"))]

    assert "".join(c.delta_content for c in chunks) == "Hi there"
    assert chunks[-1].finish_reason == "stop"


async def test_openai_sse_invalid_json_raises_provider_response_error() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="data: {bad-json}\n\n")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = OpenAIProvider(
            ProviderConfig(base_url="https://api.openai.com/v1", api_key=SecretStr("sk-test")),
            client=client,
        )
        with pytest.raises(ProviderResponseError):
            async for _ in adapter.stream_chat_completion(_sample_request("gpt-4o-mini")):
                pass


async def test_anthropic_sse_streaming_parses_events_and_usage() -> None:
    start_ev = json.dumps(
        {
            "type": "message_start",
            "message": {"model": "claude-3-5-haiku", "usage": {"input_tokens": 7}},
        }
    )
    d1 = json.dumps(
        {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Anthropic "}}
    )
    d2 = json.dumps({"type": "content_block_delta", "delta": {"type": "text_delta", "text": "SSE"}})
    end_ev = json.dumps(
        {
            "type": "message_delta",
            "delta": {"stop_reason": "end_turn"},
            "usage": {"output_tokens": 4},
        }
    )
    sse_body = (
        f"event: message_start\ndata: {start_ev}\n\n"
        f"event: content_block_delta\ndata: {d1}\n\n"
        f"event: content_block_delta\ndata: {d2}\n\n"
        f"event: message_delta\ndata: {end_ev}\n\n"
        'event: message_stop\ndata: {"type":"message_stop"}\n\n'
    )

    def handler(request: httpx.Request) -> httpx.Response:
        assert json.loads(request.content)["stream"] is True
        assert request.headers["x-api-key"] == "sk-ant-test"
        return httpx.Response(200, text=sse_body, headers={"content-type": "text/event-stream"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = AnthropicProvider(
            ProviderConfig(
                base_url="https://api.anthropic.com/v1", api_key=SecretStr("sk-ant-test")
            ),
            client=client,
        )
        chunks = [
            c async for c in adapter.stream_chat_completion(_sample_request("claude-3-5-haiku"))
        ]

    assert "".join(c.delta_content for c in chunks) == "Anthropic SSE"
    assert chunks[-1].finish_reason == "stop"
    assert chunks[-1].usage is not None
    assert chunks[-1].usage.prompt_tokens == 7
    assert chunks[-1].usage.completion_tokens == 4
    assert chunks[-1].usage.total_tokens == 11


async def test_stream_as_openai_sse_formats_frames_and_sentinel() -> None:
    provider = MockProvider(response_text="One two")
    frames = [
        frame
        async for frame in stream_as_openai_sse(
            provider.stream_chat_completion(_sample_request("mock-1")),
            request_id="req_sse_1",
        )
    ]
    assert frames[-1] == "data: [DONE]\n\n"
    first_payload = json.loads(frames[0].removeprefix("data: ").strip())
    assert first_payload["id"] == "req_sse_1"
    assert first_payload["object"] == "chat.completion.chunk"
    assert first_payload["choices"][0]["delta"]["role"] == "assistant"
    assert first_payload["choices"][0]["delta"]["content"] == "One "
