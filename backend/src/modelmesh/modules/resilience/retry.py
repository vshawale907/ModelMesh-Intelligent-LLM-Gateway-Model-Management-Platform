"""Bounded retry policy with exponential backoff, full random jitter, and Retry-After."""

from __future__ import annotations

import random
from dataclasses import dataclass

from modelmesh.providers.exceptions import ProviderError


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """Bounds retry attempts and backoff timing for transient upstream failures."""

    max_retries: int = 2
    base_delay_seconds: float = 0.5
    max_delay_seconds: float = 8.0
    max_retry_after_seconds: float = 15.0

    def __post_init__(self) -> None:
        if self.max_retries < 0:
            raise ValueError("max_retries must be non-negative.")
        if self.base_delay_seconds < 0:
            raise ValueError("base_delay_seconds must be non-negative.")
        if self.max_delay_seconds < self.base_delay_seconds:
            raise ValueError("max_delay_seconds must be >= base_delay_seconds.")

    def should_retry(self, error: ProviderError, *, retry_index: int) -> bool:
        """Return True strictly for retryable errors within the configured attempt bound.

        Permanent auth (401/403), validation (400/404/422), configuration, and malformed
        response errors have ``error.retryable == False`` and are never retried.
        """
        return error.retryable and retry_index < self.max_retries

    def compute_delay(
        self,
        *,
        retry_index: int,
        retry_after_seconds: int | None = None,
        remaining_deadline_seconds: float | None = None,
        rng: random.Random | None = None,
    ) -> float:
        """Compute full-jitter exponential backoff, honoring Retry-After up to safe ceilings."""
        generator = rng if rng is not None else random.SystemRandom()

        if retry_after_seconds is not None and retry_after_seconds > 0:
            delay = min(float(retry_after_seconds), self.max_retry_after_seconds)
        else:
            exp_cap = min(
                self.max_delay_seconds,
                self.base_delay_seconds * (2 ** max(0, retry_index)),
            )
            delay = generator.uniform(0.0, exp_cap) if exp_cap > 0 else 0.0

        if remaining_deadline_seconds is not None:
            delay = min(delay, max(0.0, remaining_deadline_seconds))

        return round(delay, 6)
