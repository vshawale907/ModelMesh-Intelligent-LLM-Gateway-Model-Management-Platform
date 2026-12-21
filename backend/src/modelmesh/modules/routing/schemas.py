"""Schemas for deterministic routing policies, candidates, context, and decisions."""

from __future__ import annotations

import uuid
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class RoutingStrategy(StrEnum):
    """Supported deterministic policy-driven routing strategies."""

    EXPLICIT = "explicit"
    AUTO = "auto"
    TASK_BASED = "task_based"
    COST_AWARE = "cost_aware"
    LATENCY_AWARE = "latency_aware"
    HEALTH_AWARE = "health_aware"


class TaskType(StrEnum):
    """Known workload task labels for rule-based task routing."""

    GENERAL = "general"
    CODING = "coding"
    REASONING = "reasoning"
    SUMMARIZATION = "summarization"
    CLASSIFICATION = "classification"
    EXTRACTION = "extraction"


class ModelCandidate(BaseModel):
    """Metadata describing a routable (provider, model) target."""

    model_config = ConfigDict(frozen=True)

    provider: str
    model: str
    context_window: int = Field(gt=0)
    input_cost_micro_usd_per_1k: int = Field(default=0, ge=0)
    output_cost_micro_usd_per_1k: int = Field(default=0, ge=0)
    capabilities: frozenset[str] = Field(default_factory=lambda: frozenset({"chat_completions"}))
    task_tags: frozenset[TaskType] = Field(default_factory=lambda: frozenset({TaskType.GENERAL}))
    priority: int = Field(default=100, ge=0)
    is_enabled: bool = True
    allowed_org_ids: frozenset[uuid.UUID] | None = None

    @property
    def key(self) -> str:
        return f"{self.provider.lower()}:{self.model}"

    def estimate_min_cost_micro_usd(self, estimated_prompt_tokens: int) -> int:
        """Compute conservative lower-bound input cost using Decimal arithmetic."""
        if estimated_prompt_tokens <= 0 or self.input_cost_micro_usd_per_1k <= 0:
            return 0
        raw = (Decimal(estimated_prompt_tokens) / Decimal(1000)) * Decimal(
            self.input_cost_micro_usd_per_1k
        )
        return int(raw.to_integral_value())


class RoutingPolicy(BaseModel):
    """Configurable routing, fallback, retry, and deadline policy."""

    model_config = ConfigDict(frozen=True)

    name: str = "default"
    strategy: RoutingStrategy = RoutingStrategy.AUTO
    task_type: TaskType | None = None
    explicit_provider: str | None = None
    explicit_model: str | None = None
    required_capabilities: frozenset[str] = Field(default_factory=frozenset)
    max_cost_micro_usd_per_1k: int | None = Field(default=None, ge=0)
    fallback_chain: tuple[tuple[str, str], ...] = ()
    retry_max_attempts: int = Field(default=2, ge=0, le=5)
    retry_base_delay_seconds: float = Field(default=0.25, ge=0.0, le=10.0)
    retry_max_delay_seconds: float = Field(default=4.0, ge=0.0, le=30.0)
    request_deadline_seconds: float = Field(default=30.0, gt=0.0, le=300.0)


class RoutingContext(BaseModel):
    """Per-request tenant, capability, budget, and workload context for candidate filtering."""

    model_config = ConfigDict(frozen=True)

    organization_id: uuid.UUID | None = None
    allowed_providers: frozenset[str] | None = None
    remaining_budget_micro_usd: int | None = Field(default=None, ge=0)
    estimated_prompt_tokens: int = Field(default=0, ge=0)
    task_type: TaskType | None = None
    required_capabilities: frozenset[str] = Field(default_factory=frozenset)


class RoutingDecision(BaseModel):
    """Auditable output describing candidate ordering and why others were filtered out."""

    model_config = ConfigDict(frozen=True)

    strategy: RoutingStrategy
    ordered_candidates: tuple[ModelCandidate, ...]
    filtered_out: dict[str, str] = Field(default_factory=dict)
    selection_reason: str
