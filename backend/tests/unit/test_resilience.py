"""Unit tests for RetryPolicy backoff/jitter and CircuitBreakerRegistry state transitions."""

from __future__ import annotations

import random

from modelmesh.modules.resilience.circuit_breaker import (
    CircuitBreakerConfig,
    CircuitBreakerRegistry,
    CircuitState,
)
from modelmesh.modules.resilience.retry import RetryPolicy
from modelmesh.providers.exceptions import (
    ProviderAuthenticationError,
    ProviderBadRequestError,
    ProviderRateLimitError,
    ProviderUnavailableError,
)


def test_retry_policy_classification_jitter_and_retry_after() -> None:
    policy = RetryPolicy(
        max_retries=2,
        base_delay_seconds=0.5,
        max_delay_seconds=4.0,
        max_retry_after_seconds=10.0,
    )
    rng = random.Random(42)  # noqa: S311 - deterministic seed for jitter unit test

    assert policy.should_retry(
        ProviderUnavailableError(provider="openai", model="gpt-4o"),
        retry_index=0,
    )
    assert policy.should_retry(
        ProviderRateLimitError(provider="openai", model="gpt-4o"),
        retry_index=1,
    )
    assert not policy.should_retry(
        ProviderRateLimitError(provider="openai", model="gpt-4o"),
        retry_index=2,
    )
    assert not policy.should_retry(
        ProviderAuthenticationError(provider="openai", model="gpt-4o"),
        retry_index=0,
    )
    assert not policy.should_retry(
        ProviderBadRequestError(provider="openai", model="gpt-4o"),
        retry_index=0,
    )

    delay_0 = policy.compute_delay(retry_index=0, rng=rng)
    assert 0.0 <= delay_0 <= 0.5
    delay_1 = policy.compute_delay(retry_index=1, rng=rng)
    assert 0.0 <= delay_1 <= 1.0

    # Honors Retry-After up to configured ceiling and remaining deadline
    assert policy.compute_delay(retry_index=0, retry_after_seconds=7) == 7.0
    assert policy.compute_delay(retry_index=0, retry_after_seconds=99) == 10.0
    assert (
        policy.compute_delay(
            retry_index=0,
            retry_after_seconds=7,
            remaining_deadline_seconds=2.5,
        )
        == 2.5
    )


def test_circuit_breaker_closed_open_half_open_recovery_and_reopen() -> None:
    now = 100.0
    breakers = CircuitBreakerRegistry(
        CircuitBreakerConfig(
            failure_threshold=2,
            recovery_timeout_seconds=15.0,
            half_open_max_calls=1,
        ),
        clock=lambda: now,
    )

    # Non-retryable error never trips the breaker
    assert breakers.record_failure("openai", "gpt-4o", retryable=False) == CircuitState.CLOSED
    assert breakers.allow_request("openai", "gpt-4o") is True

    # Two retryable failures open the circuit
    assert breakers.record_failure("openai", "gpt-4o", retryable=True) == CircuitState.CLOSED
    assert breakers.record_failure("openai", "gpt-4o", retryable=True) == CircuitState.OPEN
    assert breakers.allow_request("openai", "gpt-4o") is False

    # After cooldown -> HALF_OPEN allows exactly one probe
    now += 15.0
    assert breakers.snapshot("openai", "gpt-4o").state == CircuitState.HALF_OPEN
    assert breakers.allow_request("openai", "gpt-4o") is True
    assert breakers.allow_request("openai", "gpt-4o") is False  # Probe cap enforced

    # Failed probe re-opens immediately with fresh cooldown
    assert breakers.record_failure("openai", "gpt-4o", retryable=True) == CircuitState.OPEN
    assert breakers.allow_request("openai", "gpt-4o") is False

    # Cooldown again -> successful probe recovers circuit to CLOSED
    now += 15.0
    assert breakers.allow_request("openai", "gpt-4o") is True
    assert breakers.record_success("openai", "gpt-4o") == CircuitState.CLOSED
    assert breakers.snapshot("openai", "gpt-4o").consecutive_failures == 0
