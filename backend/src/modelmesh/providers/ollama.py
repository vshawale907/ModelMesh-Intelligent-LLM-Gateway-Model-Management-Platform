"""Local Ollama chat adapter built on async HTTPX (zero vendor SDK)."""

from __future__ import annotations

import time
from typing import Any

import httpx

from modelmesh.providers.base import BaseProvider, ProviderConfig
from modelmesh.providers.exceptions import ProviderResponseError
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
    TokenUsage,
)


class OllamaProvider(BaseProvider):
    """Async adapter for local Ollama /api/chat non-streaming inference."""

    name = "ollama"
    capabilities = ProviderCapabilities(
        chat_completions=True,
        system_messages=True,
        json_mode=True,
        tools=False,
        streaming=False,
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

    @staticmethod
    def _build_payload(request: ProviderRequest) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": request.model,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "stream": False,
        }
        options: dict[str, Any] = {}
        if request.temperature is not None:
            options["temperature"] = request.temperature
        if request.max_tokens is not None:
            options["num_predict"] = request.max_tokens
        if request.top_p is not None:
            options["top_p"] = request.top_p
        if request.stop is not None:
            options["stop"] = request.stop
        if options:
            payload["options"] = options
        return payload

    def _normalize_response(
        self,
        *,
        request_model: str,
        payload: dict[str, object],
        response: httpx.Response,
        latency_ms: int,
    ) -> ProviderResponse:
        message = payload.get("message")
        if not isinstance(message, dict) or not isinstance(message.get("content"), str):
            raise ProviderResponseError(
                "Ollama response message content was missing or invalid.",
                provider=self.name,
                model=request_model,
                upstream_status=response.status_code,
            )

        prompt_raw = payload.get("prompt_eval_count")
        eval_raw = payload.get("eval_count")
        usage: TokenUsage | None = None
        if (
            isinstance(prompt_raw, int)
            and isinstance(eval_raw, int)
            and prompt_raw >= 0
            and eval_raw >= 0
        ):
            usage = TokenUsage(
                prompt_tokens=prompt_raw,
                completion_tokens=eval_raw,
                total_tokens=prompt_raw + eval_raw,
            )

        done_reason = payload.get("done_reason")
        model_raw = payload.get("model")
        return ProviderResponse(
            provider=self.name,
            model=model_raw if isinstance(model_raw, str) and model_raw else request_model,
            content=str(message["content"]),
            finish_reason=done_reason if isinstance(done_reason, str) else "stop",
            usage=usage,
            latency_ms=latency_ms,
        )

    async def chat_completion(self, request: ProviderRequest) -> ProviderResponse:
        payload = self._build_payload(request)
        timeout = request.timeout_seconds or self._config.timeout_seconds
        url = f"{self._base_url}/api/chat"

        start = time.perf_counter()
        try:
            response = await self._client.post(url, json=payload, timeout=timeout)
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

    async def health_check(self) -> ProviderHealth:
        start = time.perf_counter()
        try:
            response = await self._client.get(
                f"{self._base_url}/api/tags",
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
