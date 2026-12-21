# ADR-0004: Redis Rate Limiting & Two-Phase PostgreSQL Budget Ledger

- **Status**: Accepted
- **Date**: 2026-12-21

## Context

Rate limiting and financial budgets solve different problems with different consistency requirements:
- **Rate limits (RPM/TPM)** protect availability at high throughput and tolerate ephemeral sliding-window state.
- **Monetary budgets (daily/monthly spend)** require durable, auditable, exact accounting with zero floating-point drift and protection against concurrent overspend — without holding PostgreSQL locks during multi-second LLM HTTP calls.

## Decision

1. Implement **RPM and TPM rate limiting in Redis** using atomic Lua scripts (sliding-window or token-bucket semantics) returning accurate `Retry-After` and remaining quota headers.
2. Implement **monetary budgets and usage tracking in PostgreSQL** using integer `micro_usd` (`BIGINT`) and `Decimal` math (`ROUND_HALF_UP`).
3. Use a **two-phase reservation protocol** around provider calls:
   - `Tx A` (short): Atomically reserve an estimated max cost against applicable org/user budgets. Reject immediately if a hard limit would be exceeded.
   - *(No DB transaction open)*: Execute routing, retries, circuit breaker, and external LLM HTTP calls.
   - `Tx B` (short): Settle actual cost, release any unused reservation, and append `usage_ledger`, `gateway_requests`, and `provider_attempts`.
4. Include an `expires_at` timestamp on `budget_reservations` so an idempotent reaper can release orphaned reservations after crashes.

## Alternatives Considered

- **PostgreSQL-only rate limiting**: Creates unnecessary row churn and write contention on the primary database under burst traffic.
- **Redis-only budget tracking**: Risks losing financial ledger accuracy on Redis restart/eviction and diverges from durable audit logs.
- **Single long DB transaction wrapping the LLM call**: Quickly exhausts the DB connection pool and causes lock timeouts during slow provider responses.

## Consequences

- **Positive**: Fast atomic rate limiting, exact auditable cost ledger, zero connection-pool stalls across slow LLM calls, safe concurrency under hard budgets.
- **Trade-off**: Slightly more code for reserve/settle/reap lifecycle, justified by correctness under concurrency and real-world LLM latency profiles.
