"""Unit tests for deterministic evaluators and multi-provider BenchmarkRunner."""

from __future__ import annotations

import httpx
from pydantic import SecretStr

from modelmesh.modules.benchmarks.runner import (
    BenchmarkItem,
    BenchmarkRunner,
    BenchmarkTarget,
)
from modelmesh.modules.benchmarks.scoring import (
    classification_label_score,
    exact_match,
    json_schema_keys_score,
    keyword_coverage,
    regex_match_score,
)
from modelmesh.providers.base import ProviderConfig
from modelmesh.providers.gemini import GeminiProvider
from modelmesh.providers.mock import MockProvider
from modelmesh.providers.registry import ProviderRegistry


def test_deterministic_evaluators() -> None:
    assert exact_match("  Paris ", "paris") == 1.0
    assert exact_match("Paris", "paris", case_sensitive=True) == 0.0
    assert keyword_coverage(
        "Retry with jitter and backoff", ["retry", "backoff", "missing"]
    ) == round(2 / 3, 4)
    assert json_schema_keys_score('{"status": "ok", "score": 1}', ["status", "score"]) == 1.0
    assert json_schema_keys_score("not json", ["status"]) == 0.0
    assert regex_match_score("Answer: 42", r"\b42\b") == 1.0
    assert classification_label_score(" Positive. ", "positive") == 1.0


async def test_benchmark_runner_compares_multiple_providers_with_real_executions() -> None:
    mock_exact = MockProvider(response_text="Paris")

    def gemini_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "modelVersion": "gemini-2.0-flash",
                "candidates": [{"content": {"parts": [{"text": "The capital is Paris."}]}}],
                "usageMetadata": {
                    "promptTokenCount": 6,
                    "candidatesTokenCount": 5,
                    "totalTokenCount": 11,
                },
            },
        )

    gemini = GeminiProvider(
        ProviderConfig(
            base_url="https://generativelanguage.googleapis.com/v1beta",
            api_key=SecretStr("test-key"),
        ),
        client=httpx.AsyncClient(transport=httpx.MockTransport(gemini_handler)),
    )

    registry = ProviderRegistry()
    registry.register(mock_exact)
    registry.register(gemini)
    runner = BenchmarkRunner(registry)

    dataset = [
        BenchmarkItem(
            prompt_id="cap-1",
            prompt="Capital of France? One word.",
            evaluator="exact_match",
            expected_text="Paris",
        ),
        BenchmarkItem(
            prompt_id="cap-2",
            prompt="Mention Paris.",
            evaluator="keyword_coverage",
            required_keywords=("paris",),
        ),
    ]
    report = await runner.run(
        dataset_name="geography-smoke",
        dataset=dataset,
        targets=[
            BenchmarkTarget(provider="mock", model="mock-gpt-4o-mini"),
            BenchmarkTarget(provider="gemini", model="gemini-2.0-flash"),
        ],
    )

    assert len(report.items) == 4
    assert len(report.summaries) == 2
    # Mock scored 1.0 on both (avg 1.0); Gemini scored 0.0 exact_match + 1.0 keyword (avg 0.5).
    assert report.summaries[0].provider == "mock"
    assert report.summaries[0].avg_score == 1.0
    assert report.summaries[1].provider == "gemini"
    assert report.summaries[1].avg_score == 0.5
    assert report.summaries[1].total_tokens == 22
    assert report.summaries[1].total_estimated_cost_micro_usd > 0
