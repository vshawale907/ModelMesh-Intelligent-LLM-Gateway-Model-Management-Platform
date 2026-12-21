"""Normalized request, response, capability, usage, and health DTOs for all providers."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

MessageRole = Literal["system", "user", "assistant"]


class ChatMessage(BaseModel):
    """Single normalized chat conversation message."""

    model_config = ConfigDict(frozen=True)

    role: MessageRole
    content: str = Field(min_length=1, max_length=200_000)


class ProviderCapabilities(BaseModel):
    """Declared feature support for a provider adapter."""

    model_config = ConfigDict(frozen=True)

    chat_completions: bool = True
    system_messages: bool = True
    json_mode: bool = False
    tools: bool = False
    streaming: bool = False
    usage_reporting: bool = True


class ProviderRequest(BaseModel):
    """Normalized non-streaming chat completion request passed to any BaseProvider."""

    model_config = ConfigDict(frozen=True)

    model: str = Field(min_length=1, max_length=160)
    messages: list[ChatMessage] = Field(min_length=1, max_length=256)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=1, le=128_000)
    top_p: float | None = Field(default=None, gt=0.0, le=1.0)
    stop: list[str] | None = Field(default=None, max_length=8)
    timeout_seconds: float | None = Field(default=None, gt=0.0, le=300.0)


class TokenUsage(BaseModel):
    """Normalized token usage counts reported by a provider."""

    model_config = ConfigDict(frozen=True)

    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)

    @model_validator(mode="after")
    def _ensure_total(self) -> TokenUsage:
        if self.total_tokens == 0 and (self.prompt_tokens > 0 or self.completion_tokens > 0):
            object.__setattr__(self, "total_tokens", self.prompt_tokens + self.completion_tokens)
        return self


class ProviderResponse(BaseModel):
    """Normalized non-streaming chat completion response returned by any BaseProvider."""

    model_config = ConfigDict(frozen=True)

    provider: str
    model: str
    content: str
    finish_reason: str | None = None
    usage: TokenUsage | None = None
    latency_ms: int = Field(ge=0)
    upstream_request_id: str | None = None


class ProviderStreamChunk(BaseModel):
    """Normalized incremental chunk emitted during SSE streaming completions."""

    model_config = ConfigDict(frozen=True)

    provider: str
    model: str
    delta_content: str = ""
    finish_reason: str | None = None
    usage: TokenUsage | None = None
    upstream_request_id: str | None = None


class ProviderHealth(BaseModel):
    """Result of a lightweight provider health/connectivity probe."""

    model_config = ConfigDict(frozen=True)

    provider: str
    healthy: bool
    latency_ms: int = Field(ge=0)
    detail: str
