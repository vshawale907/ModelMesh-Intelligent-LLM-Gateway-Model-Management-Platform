"""OpenAI-compatible Server-Sent Events (SSE) serialization helpers."""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from typing import Any

from modelmesh.providers.schemas import ProviderStreamChunk


def format_sse_data(payload: dict[str, Any] | str) -> str:
    """Format a JSON object or terminal marker (`[DONE]`) as an SSE frame."""
    body = payload if isinstance(payload, str) else json.dumps(payload, separators=(",", ":"))
    return f"data: {body}\n\n"


def serialize_stream_chunk(
    chunk: ProviderStreamChunk,
    *,
    request_id: str,
    created: int | None = None,
    include_role: bool = False,
) -> dict[str, Any]:
    """Map a normalized ProviderStreamChunk to an OpenAI chat.completion.chunk payload."""
    delta: dict[str, str] = {}
    if include_role:
        delta["role"] = "assistant"
    if chunk.delta_content:
        delta["content"] = chunk.delta_content

    event: dict[str, Any] = {
        "id": request_id,
        "object": "chat.completion.chunk",
        "created": created if created is not None else int(time.time()),
        "model": chunk.model,
        "provider": chunk.provider,
        "choices": [
            {
                "index": 0,
                "delta": delta,
                "finish_reason": chunk.finish_reason,
            }
        ],
    }
    if chunk.usage is not None:
        event["usage"] = {
            "prompt_tokens": chunk.usage.prompt_tokens,
            "completion_tokens": chunk.usage.completion_tokens,
            "total_tokens": chunk.usage.total_tokens,
        }
    return event


async def stream_as_openai_sse(
    chunks: AsyncIterator[ProviderStreamChunk],
    *,
    request_id: str,
) -> AsyncIterator[str]:
    """Convert a ProviderStreamChunk iterator into OpenAI-compatible SSE frames."""
    created = int(time.time())
    first = True
    async for chunk in chunks:
        payload = serialize_stream_chunk(
            chunk,
            request_id=request_id,
            created=created,
            include_role=first,
        )
        first = False
        yield format_sse_data(payload)
    yield format_sse_data("[DONE]")
