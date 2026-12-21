"""Benchmark dataset runner executing real provider calls and comparing deterministic scores."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Literal

from modelmesh.modules.benchmarks.scoring import (
    classification_label_score,
    exact_match,
    json_schema_keys_score,
    keyword_coverage,
    regex_match_score,
)
from modelmesh.modules.usage.calculator import calculate_cost
from modelmesh.modules.usage.pricing import DEFAULT_PRICING_CATALOG, PricingCatalog
from modelmesh.providers.exceptions import ProviderError
from modelmesh.providers.registry import ProviderRegistry
from modelmesh.providers.schemas import ChatMessage, ProviderRequest

EvaluatorType = Literal[
    "exact_match",
    "keyword_coverage",
    "json_keys",
    "regex",
    "classification",
]


@dataclass(frozen=True, slots=True)
class BenchmarkItem:
    """Single prompt + deterministic evaluation ground truth item."""

    prompt_id: str
    prompt: str
    evaluator: EvaluatorType = "exact_match"
    expected_text: str | None = None
    required_keywords: tuple[str, ...] = ()
    required_json_keys: tuple[str, ...] = ()
    regex_pattern: str | None = None
    system_prompt: str | None = None


@dataclass(frozen=True, slots=True)
class BenchmarkTarget:
    provider: str
    model: str


@dataclass(frozen=True, slots=True)
class BenchmarkItemResult:
    prompt_id: str
    provider: str
    model: str
    succeeded: bool
    latency_ms: int
    prompt_tokens: int
    completion_tokens: int
    estimated_cost_micro_usd: int
    score: float
    exact_match_score: float | None
    evaluator: EvaluatorType
    error_code: str | None = None


@dataclass(frozen=True, slots=True)
class ModelComparisonSummary:
    """Aggregate comparison row ranked deterministically across benchmarked models."""

    provider: str
    model: str
    total_items: int
    succeeded_items: int
    error_rate: float
    avg_latency_ms: float
    p95_latency_ms: int
    total_tokens: int
    total_estimated_cost_micro_usd: int
    avg_score: float
    exact_match_accuracy: float | None


@dataclass(frozen=True, slots=True)
class BenchmarkReport:
    dataset_name: str
    items: tuple[BenchmarkItemResult, ...] = field(default_factory=tuple)
    summaries: tuple[ModelComparisonSummary, ...] = field(default_factory=tuple)


def _percentile_95(values: list[int]) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1))
    return ordered[idx]


def _score_item(item: BenchmarkItem, content: str) -> tuple[float, float | None]:
    exact = exact_match(content, item.expected_text) if item.expected_text is not None else None
    if item.evaluator == "exact_match":
        return (exact if exact is not None else 0.0), exact
    if item.evaluator == "keyword_coverage":
        return keyword_coverage(content, item.required_keywords), exact
    if item.evaluator == "json_keys":
        return json_schema_keys_score(content, item.required_json_keys), exact
    if item.evaluator == "regex":
        return regex_match_score(content, item.regex_pattern or ""), exact
    return classification_label_score(content, item.expected_text or ""), exact


class BenchmarkRunner:
    """Executes the identical benchmark dataset across multiple providers/models."""

    def __init__(
        self,
        registry: ProviderRegistry,
        *,
        pricing_catalog: PricingCatalog = DEFAULT_PRICING_CATALOG,
    ) -> None:
        self._registry = registry
        self._pricing = pricing_catalog

    async def run(
        self,
        *,
        dataset_name: str,
        dataset: list[BenchmarkItem],
        targets: list[BenchmarkTarget],
        max_tokens: int = 256,
    ) -> BenchmarkReport:
        all_results: list[BenchmarkItemResult] = []
        summaries: list[ModelComparisonSummary] = []

        for target in targets:
            provider = self._registry.get(target.provider)
            target_results: list[BenchmarkItemResult] = []

            for item in dataset:
                messages: list[ChatMessage] = []
                if item.system_prompt:
                    messages.append(ChatMessage(role="system", content=item.system_prompt))
                messages.append(ChatMessage(role="user", content=item.prompt))
                request = ProviderRequest(
                    model=target.model,
                    messages=messages,
                    temperature=0.0,
                    max_tokens=max_tokens,
                )

                start = time.perf_counter()
                try:
                    response = await provider.chat_completion(request)
                except ProviderError as exc:
                    latency_ms = max(0, round((time.perf_counter() - start) * 1000))
                    res = BenchmarkItemResult(
                        prompt_id=item.prompt_id,
                        provider=target.provider,
                        model=target.model,
                        succeeded=False,
                        latency_ms=latency_ms,
                        prompt_tokens=0,
                        completion_tokens=0,
                        estimated_cost_micro_usd=0,
                        score=0.0,
                        exact_match_score=0.0 if item.expected_text is not None else None,
                        evaluator=item.evaluator,
                        error_code=exc.code,
                    )
                    target_results.append(res)
                    all_results.append(res)
                    continue

                latency_ms = max(0, round((time.perf_counter() - start) * 1000))
                prompt_toks = response.usage.prompt_tokens if response.usage else 0
                completion_toks = response.usage.completion_tokens if response.usage else 0

                try:
                    pricing = self._pricing.get_pricing(target.provider, target.model)
                    cost_micro = calculate_cost(
                        pricing=pricing,
                        input_tokens=prompt_toks,
                        output_tokens=completion_toks,
                    ).estimated_cost_micro_usd
                except Exception:
                    cost_micro = 0

                score, exact = _score_item(item, response.content)
                res = BenchmarkItemResult(
                    prompt_id=item.prompt_id,
                    provider=target.provider,
                    model=target.model,
                    succeeded=True,
                    latency_ms=latency_ms,
                    prompt_tokens=prompt_toks,
                    completion_tokens=completion_toks,
                    estimated_cost_micro_usd=cost_micro,
                    score=score,
                    exact_match_score=exact,
                    evaluator=item.evaluator,
                )
                target_results.append(res)
                all_results.append(res)

            total = len(target_results)
            succeeded = sum(1 for r in target_results if r.succeeded)
            latencies = [r.latency_ms for r in target_results]
            exact_scores = [
                r.exact_match_score for r in target_results if r.exact_match_score is not None
            ]
            summaries.append(
                ModelComparisonSummary(
                    provider=target.provider,
                    model=target.model,
                    total_items=total,
                    succeeded_items=succeeded,
                    error_rate=round((total - succeeded) / total, 4) if total else 0.0,
                    avg_latency_ms=round(sum(latencies) / total, 2) if total else 0.0,
                    p95_latency_ms=_percentile_95(latencies),
                    total_tokens=sum(r.prompt_tokens + r.completion_tokens for r in target_results),
                    total_estimated_cost_micro_usd=sum(
                        r.estimated_cost_micro_usd for r in target_results
                    ),
                    avg_score=round(sum(r.score for r in target_results) / total, 4)
                    if total
                    else 0.0,
                    exact_match_accuracy=(
                        round(sum(exact_scores) / len(exact_scores), 4) if exact_scores else None
                    ),
                )
            )

        # Deterministic ranking: highest score, then lowest cost, then lowest latency.
        summaries.sort(
            key=lambda s: (-s.avg_score, s.total_estimated_cost_micro_usd, s.avg_latency_ms)
        )
        return BenchmarkReport(
            dataset_name=dataset_name,
            items=tuple(all_results),
            summaries=tuple(summaries),
        )
