"""Deterministic MockProvider for local development, contract, and fault-injection tests."""

from __future__ import annotations

import asyncio
import time
from collections import deque
from collections.abc import AsyncIterator
from enum import StrEnum

from modelmesh.providers.base import BaseProvider
from modelmesh.providers.exceptions import (
    ProviderAuthenticationError,
    ProviderRateLimitError,
    ProviderResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from modelmesh.providers.schemas import (
    ProviderCapabilities,
    ProviderHealth,
    ProviderRequest,
    ProviderResponse,
    ProviderStreamChunk,
    TokenUsage,
)


class MockScenario(StrEnum):
    """Configurable deterministic execution outcomes for MockProvider."""

    SUCCESS = "success"
    TIMEOUT = "timeout"
    RATE_LIMIT = "rate_limit"
    SERVER_ERROR = "server_error"
    AUTH_ERROR = "auth_error"
    MALFORMED = "malformed"


class MockProvider(BaseProvider):
    """In-process deterministic provider requiring zero network access or API keys."""

    name = "mock"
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
        *,
        scenario: MockScenario = MockScenario.SUCCESS,
        scenarios: list[MockScenario] | None = None,
        response_text: str = "Mock completion response.",
        simulated_latency_seconds: float = 0.0,
        rate_limit_retry_after_seconds: int = 10,
        healthy: bool = True,
    ) -> None:
        self._default_scenario = scenario
        self._scenario_queue: deque[MockScenario] = deque(scenarios or ())
        self._response_text = response_text
        self._simulated_latency_seconds = max(0.0, simulated_latency_seconds)
        self._retry_after_seconds = rate_limit_retry_after_seconds
        self._healthy = healthy
        self.call_count = 0

    def set_scenario(self, scenario: MockScenario) -> None:
        """Override the default outcome for subsequent calls."""
        self._default_scenario = scenario

    def _next_scenario(self) -> MockScenario:
        if self._scenario_queue:
            return self._scenario_queue.popleft()
        return self._default_scenario

    async def chat_completion(self, request: ProviderRequest) -> ProviderResponse:
        start = time.perf_counter()
        self.call_count += 1
        scenario = self._next_scenario()

        if self._simulated_latency_seconds > 0:
            effective_timeout = request.timeout_seconds
            if (
                effective_timeout is not None
                and self._simulated_latency_seconds > effective_timeout
            ):
                await asyncio.sleep(effective_timeout)
                raise ProviderTimeoutError(provider=self.name, model=request.model)
            await asyncio.sleep(self._simulated_latency_seconds)

        latency_ms = max(0, round((time.perf_counter() - start) * 1000))

        if scenario == MockScenario.TIMEOUT:
            raise ProviderTimeoutError(provider=self.name, model=request.model)
        if scenario == MockScenario.RATE_LIMIT:
            raise ProviderRateLimitError(
                provider=self.name,
                model=request.model,
                upstream_status=429,
                retry_after_seconds=self._retry_after_seconds,
            )
        if scenario == MockScenario.SERVER_ERROR:
            raise ProviderUnavailableError(
                "Simulated upstream 500 error.",
                provider=self.name,
                model=request.model,
                upstream_status=500,
            )
        if scenario == MockScenario.AUTH_ERROR:
            raise ProviderAuthenticationError(
                provider=self.name,
                model=request.model,
                upstream_status=401,
            )
        if scenario == MockScenario.MALFORMED:
            raise ProviderResponseError(
                "Simulated malformed upstream response.",
                provider=self.name,
                model=request.model,
                upstream_status=200,
            )

        prompt_tokens = sum(max(1, len(msg.content.split())) for msg in request.messages)
        completion_tokens = max(1, len(self._response_text.split()))
        return ProviderResponse(
            provider=self.name,
            model=request.model,
            content=self._response_text,
            finish_reason="stop",
            usage=TokenUsage(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=prompt_tokens + completion_tokens,
            ),
            latency_ms=latency_ms,
            upstream_request_id=f"mock-req-{self.call_count}",
        )

    async def stream_chat_completion(
        self, request: ProviderRequest
    ) -> AsyncIterator[ProviderStreamChunk]:
        """Yield deterministic word-by-word chunks matching the configured MockScenario."""
        result = await self.chat_completion(request)
        words = result.content.split(" ")
        for idx, word in enumerate(words):
            suffix = " " if idx < len(words) - 1 else ""
            yield ProviderStreamChunk(
                provider=self.name,
                model=result.model,
                delta_content=f"{word}{suffix}",
                upstream_request_id=result.upstream_request_id,
            )
        yield ProviderStreamChunk(
            provider=self.name,
            model=result.model,
            delta_content="",
            finish_reason=result.finish_reason,
            usage=result.usage,
            upstream_request_id=result.upstream_request_id,
        )

    async def health_check(self) -> ProviderHealth:
        return ProviderHealth(
            provider=self.name,
            healthy=self._healthy,
            latency_ms=0,
            detail="ok" if self._healthy else "simulated unhealthy state",
        )
