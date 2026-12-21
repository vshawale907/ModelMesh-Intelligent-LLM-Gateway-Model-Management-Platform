"""OpenAI Chat Completions adapter built on async HTTPX (zero vendor SDK)."""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx

from modelmesh.providers.base import BaseProvider, ProviderConfig
from modelmesh.providers.exceptions import (
    ProviderConfigurationError,
    ProviderResponseError,
)
from modelmesh.providers.http import (
    map_http_error,
    map_transport_error,
    parse_json_object,
)
from modelmesh.providers.schemas import (
    ProviderCapabilities,
    ProviderHealth,
    ProviderRequest,
    ProviderResponse,
    ProviderStreamChunk,
    TokenUsage,
)


class OpenAIProvider(BaseProvider):
    """Async adapter for OpenAI-compatible non-streaming /chat/completions APIs."""

    name = "openai"
    capabilities = ProviderCapabilities(
        chat_completions=True,
        system_messages=True,
        json_mode=True,
        tools=True,
        streaming=True,
        usage_reporting=True,
    )

    def __init__(
        self,
        config: ProviderConfig,
        *,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._config = config
        self._base_url = config.base_url.rstrip("/")
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            timeout=config.timeout_seconds,
            follow_redirects=False,
        )

    def _build_headers(self, model: str | None) -> dict[str, str]:
        try:
            api_key = self._config.require_api_key()
        except ValueError as exc:
            raise ProviderConfigurationError(
                "OpenAI API credentials are not configured.",
                provider=self.name,
                model=model,
            ) from exc
        return {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

    @staticmethod
    def _build_payload(request: ProviderRequest) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": request.model,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "stream": False,
        }
        if request.temperature is not None:
            payload["temperature"] = request.temperature
        if request.max_tokens is not None:
            payload["max_tokens"] = request.max_tokens
        if request.top_p is not None:
            payload["top_p"] = request.top_p
        if request.stop is not None:
            payload["stop"] = request.stop
        return payload

    def _normalize_response(
        self,
        *,
        request_model: str,
        payload: dict[str, object],
        response: httpx.Response,
        latency_ms: int,
    ) -> ProviderResponse:
        choices = payload.get("choices")
        if not isinstance(choices, list) or not choices:
            raise ProviderResponseError(
                "OpenAI response did not contain any choices.",
                provider=self.name,
                model=request_model,
                upstream_status=response.status_code,
            )

        first = choices[0]
        if not isinstance(first, dict):
            raise ProviderResponseError(
                "OpenAI choice entry was malformed.",
                provider=self.name,
                model=request_model,
                upstream_status=response.status_code,
            )

        message = first.get("message")
        if not isinstance(message, dict) or not isinstance(message.get("content"), str):
            raise ProviderResponseError(
                "OpenAI response message content was missing or invalid.",
                provider=self.name,
                model=request_model,
                upstream_status=response.status_code,
            )

        finish_raw = first.get("finish_reason")
        finish_reason = finish_raw if isinstance(finish_raw, str) else None
        resolved_model = payload.get("model")
        model_name = (
            resolved_model if isinstance(resolved_model, str) and resolved_model else request_model
        )
        upstream_id = payload.get("id")
        usage = self._parse_usage(payload.get("usage"))

        return ProviderResponse(
            provider=self.name,
            model=model_name,
            content=str(message["content"]),
            finish_reason=finish_reason,
            usage=usage,
            latency_ms=latency_ms,
            upstream_request_id=(
                upstream_id
                if isinstance(upstream_id, str)
                else response.headers.get("x-request-id")
            ),
        )

    @staticmethod
    def _parse_usage(raw_usage: object) -> TokenUsage | None:
        if not isinstance(raw_usage, dict):
            return None
        prompt = raw_usage.get("prompt_tokens")
        completion = raw_usage.get("completion_tokens")
        total = raw_usage.get("total_tokens")
        if not (isinstance(prompt, int) and isinstance(completion, int)):
            return None
        if prompt < 0 or completion < 0:
            return None
        total_int = total if isinstance(total, int) and total >= 0 else prompt + completion
        return TokenUsage(
            prompt_tokens=prompt,
            completion_tokens=completion,
            total_tokens=total_int,
        )

    async def chat_completion(self, request: ProviderRequest) -> ProviderResponse:
        headers = self._build_headers(request.model)
        payload = self._build_payload(request)
        timeout = request.timeout_seconds or self._config.timeout_seconds
        url = f"{self._base_url}/chat/completions"

        start = time.perf_counter()
        try:
            response = await self._client.post(
                url,
                headers=headers,
                json=payload,
                timeout=timeout,
            )
        except httpx.HTTPError as exc:
            raise map_transport_error(provider=self.name, model=request.model, exc=exc) from exc

        latency_ms = max(0, round((time.perf_counter() - start) * 1000))
        if response.status_code >= 400:
            raise map_http_error(provider=self.name, model=request.model, response=response)

        data = parse_json_object(provider=self.name, model=request.model, response=response)
        return self._normalize_response(
            request_model=request.model,
            payload=data,
            response=response,
            latency_ms=latency_ms,
        )

    async def stream_chat_completion(
        self, request: ProviderRequest
    ) -> AsyncIterator[ProviderStreamChunk]:
        """Stream OpenAI /chat/completions SSE frames as normalized ProviderStreamChunks."""
        headers = self._build_headers(request.model)
        payload = self._build_payload(request)
        payload["stream"] = True
        timeout = request.timeout_seconds or self._config.timeout_seconds
        url = f"{self._base_url}/chat/completions"

        try:
            async with self._client.stream(
                "POST", url, headers=headers, json=payload, timeout=timeout
            ) as response:
                if response.status_code >= 400:
                    await response.aread()
                    raise map_http_error(provider=self.name, model=request.model, response=response)

                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if not data_str:
                        continue
                    if data_str == "[DONE]":
                        break
                    try:
                        event = json.loads(data_str)
                    except json.JSONDecodeError as exc:
                        raise ProviderResponseError(
                            "OpenAI SSE stream emitted invalid JSON.",
                            provider=self.name,
                            model=request.model,
                            upstream_status=response.status_code,
                        ) from exc
                    if not isinstance(event, dict):
                        continue
                    choices = event.get("choices")
                    first = choices[0] if isinstance(choices, list) and choices else None
                    delta_text = ""
                    finish_reason: str | None = None
                    if isinstance(first, dict):
                        delta = first.get("delta")
                        if isinstance(delta, dict) and isinstance(delta.get("content"), str):
                            delta_text = delta["content"]
                        finish_raw = first.get("finish_reason")
                        finish_reason = finish_raw if isinstance(finish_raw, str) else None
                    usage = self._parse_usage(event.get("usage"))
                    resolved_model = event.get("model")
                    model_name = (
                        resolved_model
                        if isinstance(resolved_model, str) and resolved_model
                        else request.model
                    )
                    upstream_id = event.get("id")
                    if delta_text or finish_reason is not None or usage is not None:
                        yield ProviderStreamChunk(
                            provider=self.name,
                            model=model_name,
                            delta_content=delta_text,
                            finish_reason=finish_reason,
                            usage=usage,
                            upstream_request_id=upstream_id
                            if isinstance(upstream_id, str)
                            else None,
                        )
        except httpx.HTTPError as exc:
            raise map_transport_error(provider=self.name, model=request.model, exc=exc) from exc

    async def health_check(self) -> ProviderHealth:
        start = time.perf_counter()
        try:
            headers = self._build_headers(None)
        except ProviderConfigurationError:
            return ProviderHealth(
                provider=self.name,
                healthy=False,
                latency_ms=0,
                detail="missing_credentials",
            )

        try:
            response = await self._client.get(
                f"{self._base_url}/models",
                headers=headers,
                timeout=self._config.health_check_timeout_seconds,
            )
            latency_ms = max(0, round((time.perf_counter() - start) * 1000))
            if response.status_code == 200:
                return ProviderHealth(
                    provider=self.name,
                    healthy=True,
                    latency_ms=latency_ms,
                    detail="ok",
                )
            return ProviderHealth(
                provider=self.name,
                healthy=False,
                latency_ms=latency_ms,
                detail=f"http_{response.status_code}",
            )
        except httpx.HTTPError:
            latency_ms = max(0, round((time.perf_counter() - start) * 1000))
            return ProviderHealth(
                provider=self.name,
                healthy=False,
                latency_ms=latency_ms,
                detail="unreachable",
            )

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()
