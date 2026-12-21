"""Abstract BaseProvider contract and immutable provider configuration."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass

from pydantic import SecretStr

from modelmesh.providers.exceptions import ProviderResponseError
from modelmesh.providers.schemas import (
    ProviderCapabilities,
    ProviderHealth,
    ProviderRequest,
    ProviderResponse,
    ProviderStreamChunk,
)


@dataclass(frozen=True, slots=True)
class ProviderConfig:
    """Immutable server-side configuration passed to a provider adapter."""

    base_url: str
    api_key: SecretStr | None = None
    timeout_seconds: float = 30.0
    health_check_timeout_seconds: float = 5.0

    def require_api_key(self) -> str:
        """Return the plaintext secret only inside the outbound auth header builder."""
        if self.api_key is None or not self.api_key.get_secret_value().strip():
            raise ValueError("API key is missing.")
        return self.api_key.get_secret_value().strip()


class BaseProvider(ABC):
    """Common async contract implemented by every LLM provider adapter."""

    name: str
    capabilities: ProviderCapabilities

    @abstractmethod
    async def chat_completion(self, request: ProviderRequest) -> ProviderResponse:
        """Execute a normalized non-streaming chat completion request."""

    def stream_chat_completion(
        self, request: ProviderRequest
    ) -> AsyncIterator[ProviderStreamChunk]:
        """Yield incremental chunks for SSE streaming chat completions."""

        async def _unsupported() -> AsyncIterator[ProviderStreamChunk]:
            raise ProviderResponseError(
                f"Streaming is not supported by provider '{self.name}'.",
                provider=self.name,
                model=request.model,
            )
            yield  # pragma: no cover

        return _unsupported()

    @abstractmethod
    async def health_check(self) -> ProviderHealth:
        """Check whether the provider is configured and reachable."""

    async def aclose(self) -> None:
        """Release any adapter-owned network resources (no-op by default)."""
        return None
