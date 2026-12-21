"""EWMA latency and recent failure-rate tracker per (provider, model)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ModelTelemetryStats:
    """Observed runtime statistics used by latency-aware and health-aware routing."""

    ewma_latency_ms: float | None
    sample_count: int
    failure_rate: float


@dataclass
class _Entry:
    ewma_latency_ms: float | None = None
    successes: int = 0
    failures: int = 0


class ModelHealthTracker:
    """Tracks exponential moving average latency and rolling success/failure ratios."""

    def __init__(self, *, alpha: float = 0.3) -> None:
        if not (0.0 < alpha <= 1.0):
            raise ValueError("alpha must be in (0, 1].")
        self._alpha = alpha
        self._entries: dict[str, _Entry] = {}

    @staticmethod
    def _key(provider: str, model: str) -> str:
        return f"{provider.strip().lower()}:{model.strip()}"

    def record_success(self, provider: str, model: str, *, latency_ms: int) -> None:
        entry = self._entries.setdefault(self._key(provider, model), _Entry())
        entry.successes += 1
        sample = max(0.0, float(latency_ms))
        if entry.ewma_latency_ms is None:
            entry.ewma_latency_ms = sample
        else:
            entry.ewma_latency_ms = (
                self._alpha * sample + (1.0 - self._alpha) * entry.ewma_latency_ms
            )

    def record_failure(self, provider: str, model: str) -> None:
        entry = self._entries.setdefault(self._key(provider, model), _Entry())
        entry.failures += 1

    def stats(self, provider: str, model: str) -> ModelTelemetryStats:
        entry = self._entries.get(self._key(provider, model))
        if entry is None:
            return ModelTelemetryStats(ewma_latency_ms=None, sample_count=0, failure_rate=0.0)
        total = entry.successes + entry.failures
        failure_rate = (entry.failures / total) if total > 0 else 0.0
        return ModelTelemetryStats(
            ewma_latency_ms=entry.ewma_latency_ms,
            sample_count=total,
            failure_rate=failure_rate,
        )
