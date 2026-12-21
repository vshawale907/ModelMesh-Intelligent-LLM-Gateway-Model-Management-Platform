"""Anthropic Messages API adapter built on async HTTPX (zero vendor SDK)."""

from __future__ import annotations

import time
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
    TokenUsage,
)

ANTHROPIC_API_VERSION = "2023-06-01"


class AnthropicProvider(BaseProvider):
    """Async adapter for Anthropic /v1/messages non-streaming chat completions."""

    name = "anthropic"
    capabilities = ProviderCapabilities(
        chat_completions=True,
        system_messages=True,
        json_mode=False,
        tools=True,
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

    def _build_headers(self, model: str | None) -> dict[str, str]:
        try:
            api_key = self._config.require_api_key()
        except ValueError as exc:
            raise ProviderConfigurationError(
                "Anthropic API credentials are not configured.",
                provider=self.name,
                model=model,
            ) from exc
        return {
            "x-api-key": api_key,
            "anthropic-version": ANTHROPIC_API_VERSION,
            "Content-Type": "application/json",
        }

    @staticmethod
    def _build_payload(request: ProviderRequest) -> dict[str, Any]:
        system_texts: list[str] = []
        messages: list[dict[str, str]] = []
        for msg in request.messages:
            if msg.role == "system":
                system_texts.append(msg.content)
            else:
                messages.append({"role": msg.role, "content": msg.content})

        if not messages:
            messages.append({"role": "user", "content": " "})

        payload: dict[str, Any] = {
            "model": request.model,
            "messages": messages,
            "max_tokens": request.max_tokens or 1024,
        }
        if system_texts:
            payload["system"] = "\n\n".join(system_texts)
        if request.temperature is not None:
            payload["temperature"] = min(1.0, request.temperature)
        if request.top_p is not None:
            payload["top_p"] = request.top_p
        if request.stop is not None:
            payload["stop_sequences"] = request.stop
        return payload

    def _normalize_response(
        self,
        *,
        request_model: str,
        payload: dict[str, object],
        response: httpx.Response,
        latency_ms: int,
    ) -> ProviderResponse:
        blocks = payload.get("content")
        if not isinstance(blocks, list) or not blocks:
            raise ProviderResponseError(
                "Anthropic response did not contain any content blocks.",
                provider=self.name,
                model=request_model,
                upstream_status=response.status_code,
            )

        texts = [
            block["text"]
            for block in blocks
            if isinstance(block, dict)
            and block.get("type") == "text"
            and isinstance(block.get("text"), str)
        ]
        if not texts:
            raise ProviderResponseError(
                "Anthropic response contained no text output.",
                provider=self.name,
                model=request_model,
                upstream_status=response.status_code,
            )

        stop_reason = payload.get("stop_reason")
        finish_reason = (
            "stop"
            if stop_reason == "end_turn"
            else (stop_reason if isinstance(stop_reason, str) else None)
        )
        raw_usage = payload.get("usage")
        usage: TokenUsage | None = None
        if isinstance(raw_usage, dict):
            in_tok = raw_usage.get("input_tokens")
            out_tok = raw_usage.get("output_tokens")
            if (
                isinstance(in_tok, int)
                and isinstance(out_tok, int)
                and in_tok >= 0
                and out_tok >= 0
            ):
                usage = TokenUsage(
                    prompt_tokens=in_tok,
                    completion_tokens=out_tok,
                    total_tokens=in_tok + out_tok,
                )

        model_raw = payload.get("model")
        req_id_raw = payload.get("id")
        return ProviderResponse(
            provider=self.name,
            model=model_raw if isinstance(model_raw, str) and model_raw else request_model,
            content="".join(texts),
            finish_reason=finish_reason,
            usage=usage,
            latency_ms=latency_ms,
            upstream_request_id=(
                req_id_raw if isinstance(req_id_raw, str) else response.headers.get("request-id")
            ),
        )

    async def chat_completion(self, request: ProviderRequest) -> ProviderResponse:
        headers = self._build_headers(request.model)
        payload = self._build_payload(request)
        timeout = request.timeout_seconds or self._config.timeout_seconds
        url = f"{self._base_url}/messages"

        start = time.perf_counter()
        try:
            response = await self._client.post(url, headers=headers, json=payload, timeout=timeout)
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
