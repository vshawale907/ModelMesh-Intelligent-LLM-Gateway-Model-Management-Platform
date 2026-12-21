"""Google Gemini generateContent adapter built on async HTTPX (zero vendor SDK)."""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import quote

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


class GeminiProvider(BaseProvider):
    """Async adapter for Google Gemini REST API using x-goog-api-key header auth."""

    name = "gemini"
    capabilities = ProviderCapabilities(
        chat_completions=True,
        system_messages=True,
        json_mode=True,
        tools=False,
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
                "Gemini API credentials are not configured.",
                provider=self.name,
                model=model,
            ) from exc
        # Send API key in header rather than ?key= query param to avoid URL/log leakage.
        return {
            "x-goog-api-key": api_key,
            "Content-Type": "application/json",
        }

    @staticmethod
    def _build_payload(request: ProviderRequest) -> dict[str, Any]:
        system_parts: list[dict[str, str]] = []
        contents: list[dict[str, Any]] = []

        for msg in request.messages:
            if msg.role == "system":
                system_parts.append({"text": msg.content})
            else:
                gemini_role = "model" if msg.role == "assistant" else "user"
                contents.append({"role": gemini_role, "parts": [{"text": msg.content}]})

        if not contents:
            contents.append({"role": "user", "parts": [{"text": ""}]})

        payload: dict[str, Any] = {"contents": contents}
        if system_parts:
            payload["systemInstruction"] = {"parts": system_parts}

        gen_config: dict[str, Any] = {}
        if request.temperature is not None:
            gen_config["temperature"] = request.temperature
        if request.max_tokens is not None:
            gen_config["maxOutputTokens"] = request.max_tokens
        if request.top_p is not None:
            gen_config["topP"] = request.top_p
        if request.stop is not None:
            gen_config["stopSequences"] = request.stop
        if gen_config:
            payload["generationConfig"] = gen_config

        return payload

    def _normalize_response(
        self,
        *,
        request_model: str,
        payload: dict[str, object],
        response: httpx.Response,
        latency_ms: int,
    ) -> ProviderResponse:
        candidates = payload.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            raise ProviderResponseError(
                "Gemini response did not contain any candidates.",
                provider=self.name,
                model=request_model,
                upstream_status=response.status_code,
            )

        first = candidates[0]
        if not isinstance(first, dict):
            raise ProviderResponseError(
                "Gemini candidate entry was malformed.",
                provider=self.name,
                model=request_model,
                upstream_status=response.status_code,
            )

        content_obj = first.get("content")
        parts = content_obj.get("parts") if isinstance(content_obj, dict) else None
        if not isinstance(parts, list) or not parts:
            raise ProviderResponseError(
                "Gemini response content parts were missing or invalid.",
                provider=self.name,
                model=request_model,
                upstream_status=response.status_code,
            )

        text_chunks = [
            part["text"]
            for part in parts
            if isinstance(part, dict) and isinstance(part.get("text"), str)
        ]
        if not text_chunks:
            raise ProviderResponseError(
                "Gemini response contained no text output.",
                provider=self.name,
                model=request_model,
                upstream_status=response.status_code,
            )

        finish_raw = first.get("finishReason")
        finish_reason = finish_raw.lower() if isinstance(finish_raw, str) else None
        usage = self._parse_usage(payload.get("usageMetadata"))
        model_version = payload.get("modelVersion")
        resolved_model = (
            model_version if isinstance(model_version, str) and model_version else request_model
        )

        return ProviderResponse(
            provider=self.name,
            model=resolved_model,
            content="".join(text_chunks),
            finish_reason=finish_reason,
            usage=usage,
            latency_ms=latency_ms,
            upstream_request_id=response.headers.get("x-request-id"),
        )

    @staticmethod
    def _parse_usage(raw_usage: object) -> TokenUsage | None:
        if not isinstance(raw_usage, dict):
            return None
        prompt = raw_usage.get("promptTokenCount")
        completion = raw_usage.get("candidatesTokenCount")
        total = raw_usage.get("totalTokenCount")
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
        safe_model = quote(request.model, safe=".-_:")
        url = f"{self._base_url}/models/{safe_model}:generateContent"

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
        """Stream Gemini :streamGenerateContent?alt=sse events using header auth."""
        headers = self._build_headers(request.model)
        payload = self._build_payload(request)
        timeout = request.timeout_seconds or self._config.timeout_seconds
        safe_model = quote(request.model, safe=".-_:")
        url = f"{self._base_url}/models/{safe_model}:streamGenerateContent?alt=sse"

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
                    try:
                        event = json.loads(data_str)
                    except json.JSONDecodeError as exc:
                        raise ProviderResponseError(
                            "Gemini SSE stream emitted invalid JSON.",
                            provider=self.name,
                            model=request.model,
                            upstream_status=response.status_code,
                        ) from exc
                    if not isinstance(event, dict):
                        continue
                    delta_text = ""
                    finish_reason: str | None = None
                    candidates = event.get("candidates")
                    first = candidates[0] if isinstance(candidates, list) and candidates else None
                    if isinstance(first, dict):
                        content_obj = first.get("content")
                        parts = content_obj.get("parts") if isinstance(content_obj, dict) else None
                        if isinstance(parts, list):
                            delta_text = "".join(
                                p["text"]
                                for p in parts
                                if isinstance(p, dict) and isinstance(p.get("text"), str)
                            )
                        finish_raw = first.get("finishReason")
                        finish_reason = finish_raw.lower() if isinstance(finish_raw, str) else None
                    usage = self._parse_usage(event.get("usageMetadata"))
                    model_version = event.get("modelVersion")
                    resolved_model = (
                        model_version
                        if isinstance(model_version, str) and model_version
                        else request.model
                    )
                    if delta_text or finish_reason is not None or usage is not None:
                        yield ProviderStreamChunk(
                            provider=self.name,
                            model=resolved_model,
                            delta_content=delta_text,
                            finish_reason=finish_reason,
                            usage=usage,
                            upstream_request_id=response.headers.get("x-request-id"),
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
