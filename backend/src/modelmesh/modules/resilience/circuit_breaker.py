"""Per-(provider, model) circuit breaker state machine with cooldown and half-open probes."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum


class CircuitState(StrEnum):
    """Standard three-state circuit breaker model."""

    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


@dataclass(frozen=True, slots=True)
class CircuitBreakerConfig:
    """Thresholds controlling failure opening, cooldown, and half-open recovery."""

    failure_threshold: int = 5
    recovery_timeout_seconds: float = 30.0
    half_open_max_calls: int = 1

    def __post_init__(self) -> None:
        if self.failure_threshold < 1:
            raise ValueError("failure_threshold must be >= 1.")
        if self.recovery_timeout_seconds <= 0:
            raise ValueError("recovery_timeout_seconds must be > 0.")
        if self.half_open_max_calls < 1:
            raise ValueError("half_open_max_calls must be >= 1.")


@dataclass(frozen=True, slots=True)
class CircuitBreakerSnapshot:
    """Read-only snapshot of a circuit breaker's state for routing and telemetry."""

    key: str
    state: CircuitState
    consecutive_failures: int
    half_open_in_flight: int
    opened_at: float | None


@dataclass
class _BreakerEntry:
    state: CircuitState = CircuitState.CLOSED
    consecutive_failures: int = 0
    opened_at: float | None = None
    half_open_in_flight: int = 0
    half_open_successes: int = 0


class CircuitBreakerRegistry:
    """In-memory circuit breaker registry keyed by (provider, model).

    Uses an injectable monotonic clock for deterministic testing of cooldown windows.
    """

    def __init__(
        self,
        config: CircuitBreakerConfig | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._config = config or CircuitBreakerConfig()
        self._clock = clock
        self._entries: dict[str, _BreakerEntry] = {}

    @staticmethod
    def make_key(provider: str, model: str) -> str:
        return f"{provider.strip().lower()}:{model.strip()}"

    def _get(self, provider: str, model: str) -> _BreakerEntry:
        key = self.make_key(provider, model)
        entry = self._entries.get(key)
        if entry is None:
            entry = _BreakerEntry()
            self._entries[key] = entry
        return entry

    def _advance_if_cooldown_elapsed(self, entry: _BreakerEntry, now: float) -> None:
        if (
            entry.state == CircuitState.OPEN
            and entry.opened_at is not None
            and (now - entry.opened_at) >= self._config.recovery_timeout_seconds
        ):
            entry.state = CircuitState.HALF_OPEN
            entry.half_open_in_flight = 0
            entry.half_open_successes = 0

    def snapshot(self, provider: str, model: str) -> CircuitBreakerSnapshot:
        now = self._clock()
        entry = self._get(provider, model)
        self._advance_if_cooldown_elapsed(entry, now)
        return CircuitBreakerSnapshot(
            key=self.make_key(provider, model),
            state=entry.state,
            consecutive_failures=entry.consecutive_failures,
            half_open_in_flight=entry.half_open_in_flight,
            opened_at=entry.opened_at,
        )

    def is_available(self, provider: str, model: str) -> bool:
        """Non-mutating availability check used during routing candidate selection."""
        snap = self.snapshot(provider, model)
        if snap.state == CircuitState.CLOSED:
            return True
        if snap.state == CircuitState.HALF_OPEN:
            return snap.half_open_in_flight < self._config.half_open_max_calls
        return False

    def allow_request(self, provider: str, model: str) -> bool:
        """Reserve execution permission for a call, consuming a half-open probe slot if needed."""
        now = self._clock()
        entry = self._get(provider, model)
        self._advance_if_cooldown_elapsed(entry, now)

        if entry.state == CircuitState.CLOSED:
            return True
        if entry.state == CircuitState.HALF_OPEN:
            if entry.half_open_in_flight < self._config.half_open_max_calls:
                entry.half_open_in_flight += 1
                return True
            return False
        return False

    def record_success(self, provider: str, model: str) -> CircuitState:
        """Record a successful call, closing the circuit if half-open recovery succeeds."""
        entry = self._get(provider, model)
        if entry.state == CircuitState.HALF_OPEN:
            entry.half_open_in_flight = max(0, entry.half_open_in_flight - 1)
            entry.half_open_successes += 1
            if entry.half_open_successes >= self._config.half_open_max_calls:
                entry.state = CircuitState.CLOSED
                entry.consecutive_failures = 0
                entry.opened_at = None
                entry.half_open_successes = 0
        else:
            entry.consecutive_failures = 0
            entry.opened_at = None
        return entry.state

    def record_failure(self, provider: str, model: str, *, retryable: bool) -> CircuitState:
        """Record an upstream failure; opens circuit on threshold or failed half-open probe.

        Non-retryable client/validation errors do NOT trip the provider circuit breaker.
        """
        entry = self._get(provider, model)
        now = self._clock()

        if entry.state == CircuitState.HALF_OPEN:
            entry.half_open_in_flight = max(0, entry.half_open_in_flight - 1)
            if retryable:
                entry.state = CircuitState.OPEN
                entry.opened_at = now
                entry.half_open_successes = 0
            return entry.state

        if not retryable:
            return entry.state

        entry.consecutive_failures += 1
        if entry.consecutive_failures >= self._config.failure_threshold:
            entry.state = CircuitState.OPEN
            entry.opened_at = now
        return entry.state
