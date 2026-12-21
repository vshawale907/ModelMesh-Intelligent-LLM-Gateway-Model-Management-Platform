"""Unit tests verifying GatewayService dispatches uniformly without automatic fallback."""

from __future__ import annotations

import httpx
import pytest
from pydantic import SecretStr

from modelmesh.core.config import Settings
from modelmesh.modules.gateway.service import GatewayService
from modelmesh.providers.base import ProviderConfig
from modelmesh.providers.exceptions import ProviderConfigurationError, ProviderUnavailableError
from modelmesh.providers.gemini import GeminiProvider
from modelmesh.providers.mock import MockProvider, MockScenario
from modelmesh.providers.openai import OpenAIProvider
from modelmesh.providers.registry import ProviderRegistry, build_default_provider_registry
from modelmesh.providers.schemas import ChatMessage, ProviderRequest

_REQUEST = ProviderRequest(
    model="demo-model",
    messages=[ChatMessage(role="user", content="Ping")],
)


async def test_gateway_calls_mock_openai_and_gemini_via_single_interface() -> None:
    def openai_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "gpt-4o-mini",
                "choices": [{"message": {"content": "from-openai"}, "finish_reason": "stop"}],
            },
        )

    def gemini_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "modelVersion": "gemini-2.0-flash",
                "candidates": [{"content": {"parts": [{"text": "from-gemini"}]}}],
            },
        )

    registry = ProviderRegistry()
    registry.register(MockProvider(response_text="from-mock"))
    registry.register(
        OpenAIProvider(
            ProviderConfig(base_url="https://api.openai.com/v1", api_key=SecretStr("k1")),
            client=httpx.AsyncClient(transport=httpx.MockTransport(openai_handler)),
        )
    )
    registry.register(
        GeminiProvider(
            ProviderConfig(
                base_url="https://generativelanguage.googleapis.com/v1beta",
                api_key=SecretStr("k2"),
            ),
            client=httpx.AsyncClient(transport=httpx.MockTransport(gemini_handler)),
        )
    )

    gateway = GatewayService(registry)
    assert gateway.list_providers() == ["gemini", "mock", "openai"]

    assert (
        await gateway.chat_completion(provider_name="mock", request=_REQUEST)
    ).content == "from-mock"
    assert (
        await gateway.chat_completion(provider_name="openai", request=_REQUEST)
    ).content == "from-openai"
    assert (
        await gateway.chat_completion(provider_name="gemini", request=_REQUEST)
    ).content == "from-gemini"

    health = await gateway.check_providers_health()
    assert health["mock"].healthy is True


async def test_gateway_does_not_auto_fallback_on_provider_error() -> None:
    failing_primary = MockProvider(scenario=MockScenario.SERVER_ERROR)
    registry = ProviderRegistry()
    registry.register(failing_primary)

    gateway = GatewayService(registry)
    with pytest.raises(ProviderUnavailableError):
        await gateway.chat_completion(provider_name="mock", request=_REQUEST)
    assert failing_primary.call_count == 1

    with pytest.raises(ProviderConfigurationError):
        await gateway.chat_completion(provider_name="nonexistent", request=_REQUEST)


async def test_build_default_provider_registry_loads_settings_securely(
    test_settings: Settings,
) -> None:
    registry = build_default_provider_registry(test_settings)
    try:
        assert registry.list_names() == ["anthropic", "gemini", "mock", "ollama", "openai"]
        caps = registry.capabilities()
        assert caps["openai"].tools is True
        assert caps["gemini"].chat_completions is True
        assert caps["mock"].usage_reporting is True
    finally:
        await registry.aclose()
