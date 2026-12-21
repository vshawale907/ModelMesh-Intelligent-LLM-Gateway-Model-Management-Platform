"""Provider registry managing configured adapters and lifecycle cleanup."""

from __future__ import annotations

import asyncio

import httpx

from modelmesh.core.config import Settings
from modelmesh.core.ssrf import validate_provider_base_url
from modelmesh.providers.anthropic import AnthropicProvider
from modelmesh.providers.base import BaseProvider, ProviderConfig
from modelmesh.providers.exceptions import ProviderConfigurationError
from modelmesh.providers.gemini import GeminiProvider
from modelmesh.providers.mock import MockProvider
from modelmesh.providers.ollama import OllamaProvider
from modelmesh.providers.openai import OpenAIProvider
from modelmesh.providers.schemas import ProviderCapabilities, ProviderHealth


class ProviderRegistry:
    """Lookup and lifecycle registry decoupling callers from concrete provider adapters."""

    def __init__(self, providers: dict[str, BaseProvider] | None = None) -> None:
        self._providers: dict[str, BaseProvider] = dict(providers or {})

    def register(self, provider: BaseProvider) -> None:
        self._providers[provider.name.lower()] = provider

    def get(self, name: str) -> BaseProvider:
        normalized = name.strip().lower()
        provider = self._providers.get(normalized)
        if provider is None:
            raise ProviderConfigurationError(
                f"Provider '{normalized}' is not registered or enabled.",
                provider=normalized,
                code="provider_not_found",
                http_status=404,
            )
        return provider

    def list_names(self) -> list[str]:
        return sorted(self._providers.keys())

    def capabilities(self) -> dict[str, ProviderCapabilities]:
        return {name: provider.capabilities for name, provider in self._providers.items()}

    async def health_check_all(self) -> dict[str, ProviderHealth]:
        names = self.list_names()
        results = await asyncio.gather(
            *(self._providers[name].health_check() for name in names),
        )
        return dict(zip(names, results, strict=True))

    async def aclose(self) -> None:
        await asyncio.gather(*(p.aclose() for p in self._providers.values()))


def build_default_provider_registry(
    settings: Settings,
    *,
    http_client: httpx.AsyncClient | None = None,
) -> ProviderRegistry:
    """Construct the standard registry securely from application Settings."""
    registry = ProviderRegistry()

    openai_url = validate_provider_base_url(
        settings.openai_base_url,
        allowed_hosts=settings.provider_allowed_hosts,
        allow_private=settings.allow_private_provider_hosts,
    )
    registry.register(
        OpenAIProvider(
            ProviderConfig(
                base_url=openai_url,
                api_key=settings.openai_api_key,
                timeout_seconds=settings.default_provider_timeout_seconds,
                health_check_timeout_seconds=settings.health_check_timeout_seconds,
            ),
            client=http_client,
        )
    )

    gemini_url = validate_provider_base_url(
        settings.gemini_base_url,
        allowed_hosts=settings.provider_allowed_hosts,
        allow_private=settings.allow_private_provider_hosts,
    )
    registry.register(
        GeminiProvider(
            ProviderConfig(
                base_url=gemini_url,
                api_key=settings.gemini_api_key,
                timeout_seconds=settings.default_provider_timeout_seconds,
                health_check_timeout_seconds=settings.health_check_timeout_seconds,
            ),
            client=http_client,
        )
    )

    anthropic_url = validate_provider_base_url(
        settings.anthropic_base_url,
        allowed_hosts=settings.provider_allowed_hosts,
        allow_private=settings.allow_private_provider_hosts,
    )
    registry.register(
        AnthropicProvider(
            ProviderConfig(
                base_url=anthropic_url,
                api_key=settings.anthropic_api_key,
                timeout_seconds=settings.default_provider_timeout_seconds,
                health_check_timeout_seconds=settings.health_check_timeout_seconds,
            ),
            client=http_client,
        )
    )

    ollama_url = validate_provider_base_url(
        settings.ollama_base_url,
        allowed_hosts=settings.provider_allowed_hosts,
        allow_private=settings.allow_private_provider_hosts,
    )
    registry.register(
        OllamaProvider(
            ProviderConfig(
                base_url=ollama_url,
                api_key=None,
                timeout_seconds=settings.default_provider_timeout_seconds,
                health_check_timeout_seconds=settings.health_check_timeout_seconds,
            ),
            client=http_client,
        )
    )

    if settings.enable_mock_provider:
        registry.register(MockProvider())

    return registry
