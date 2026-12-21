# ADR-0002: Unified Async Provider Abstraction & Resilience Pipeline

- **Status**: Accepted
- **Date**: 2026-12-21

## Context

LLM providers differ in URL structure, auth headers, request/response schemas, token usage reporting, and error formats. Coupling routing or gateway logic to vendor SDKs creates lock-in, inconsistent timeouts, hidden retry loops, and hard-to-test failure paths.

## Decision

1. Define a minimal, typed async `LLMProvider` protocol in `providers/base.py` with normalized `ProviderRequest`, `ProviderResponse`, `TokenUsage`, and typed error classification (`retryable` vs `fatal`).
2. Implement adapters using shared **`httpx.AsyncClient`** pools (disabling opaque SDK auto-retries) so ModelMesh owns all timeouts, retries, jitter, circuit breaking, and fallback decisions in `modules/resilience/` and `modules/routing/`.
3. Build a deterministic **Mock provider** first so contract, retry, breaker, fallback, and concurrency tests run reliably without external API keys or network flakiness.
4. Keep `providers/` free of FastAPI and SQLAlchemy imports.

## Alternatives Considered

- **Wrapping official vendor SDKs directly**: Rejected because vendor SDKs embed inconsistent retry/timeout defaults and heavier dependency graphs that fight centralized resilience control.
- **Delegating to a third-party gateway library (e.g., LiteLLM)**: Rejected because building and owning the routing, resilience, SSRF validation, and accounting engine is a core architectural objective of ModelMesh.

## Consequences

- **Positive**: Predictable, deterministic failure handling; single place to enforce SSRF and timeouts; complete per-attempt telemetry; trivial addition of future providers (e.g., Anthropic).
- **Trade-off**: Slight upfront effort to maintain adapter payload mappers and contract tests when vendor APIs evolve.
