"""OpenAI-compatible public gateway schemas for /v1/chat/completions and /v1/models."""

from __future__ import annotations

import time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from modelmesh.providers.schemas import ChatMessage, ProviderResponse


class ChatCompletionRequest(BaseModel):
    """Validated non-streaming OpenAI-compatible chat completion request."""

    model_config = ConfigDict(extra="ignore")

    model: str = Field(min_length=1, max_length=160)
    messages: list[ChatMessage] = Field(min_length=1, max_length=256)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=1, le=128_000)
    top_p: float | None = Field(default=None, gt=0.0, le=1.0)
    stop: str | list[str] | None = None
    stream: bool = False
    user: str | None = Field(default=None, max_length=128)

    @field_validator("model")
    @classmethod
    def _strip_model(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("model must not be empty.")
        return cleaned

    @field_validator("stop")
    @classmethod
    def _normalize_stop(cls, value: str | list[str] | None) -> list[str] | None:
        if value is None:
            return None
        if isinstance(value, str):
            return [value] if value else None
        cleaned = [item for item in value if item]
        if len(cleaned) > 8:
            raise ValueError("stop may contain at most 8 sequences.")
        return cleaned or None

    def to_stop_list(self) -> list[str] | None:
        if self.stop is None:
            return None
        return [self.stop] if isinstance(self.stop, str) else list(self.stop)


class ChatCompletionChoiceMessage(BaseModel):
    role: Literal["assistant"] = "assistant"
    content: str


class ChatCompletionChoice(BaseModel):
    index: int = 0
    message: ChatCompletionChoiceMessage
    finish_reason: str | None = "stop"


class ChatCompletionUsage(BaseModel):
    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)


class ChatCompletionResponse(BaseModel):
    """OpenAI-compatible chat completion response enriched with ModelMesh metadata."""

    id: str
    object: Literal["chat.completion"] = "chat.completion"
    created: int
    model: str
    provider: str
    choices: list[ChatCompletionChoice]
    usage: ChatCompletionUsage | None = None
    estimated_cost_micro_usd: int = Field(default=0, ge=0)
    fallback_used: bool = False
    attempt_count: int = Field(default=1, ge=1)

    @classmethod
    def from_provider_response(
        cls,
        *,
        request_id: str,
        response: ProviderResponse,
        estimated_cost_micro_usd: int,
        fallback_used: bool,
        attempt_count: int,
    ) -> ChatCompletionResponse:
        usage = (
            ChatCompletionUsage(
                prompt_tokens=response.usage.prompt_tokens,
                completion_tokens=response.usage.completion_tokens,
                total_tokens=response.usage.total_tokens,
            )
            if response.usage is not None
            else None
        )
        return cls(
            id=request_id,
            created=int(time.time()),
            model=response.model,
            provider=response.provider,
            choices=[
                ChatCompletionChoice(
                    index=0,
                    message=ChatCompletionChoiceMessage(content=response.content),
                    finish_reason=response.finish_reason,
                )
            ],
            usage=usage,
            estimated_cost_micro_usd=max(0, estimated_cost_micro_usd),
            fallback_used=fallback_used,
            attempt_count=max(1, attempt_count),
        )


class GatewayModelCard(BaseModel):
    id: str
    object: Literal["model"] = "model"
    owned_by: str
    context_window: int


class GatewayModelListResponse(BaseModel):
    object: Literal["list"] = "list"
    data: list[GatewayModelCard]
