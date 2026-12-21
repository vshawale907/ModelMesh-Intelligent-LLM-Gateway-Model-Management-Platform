# Architecture & Design Rules

## Modular Monolith Boundaries

1. Every domain lives under `backend/src/modelmesh/modules/<domain>/`:
   - `models.py` — SQLAlchemy 2.x ORM models (mapped columns, explicit constraints & indexes)
   - `schemas.py` — Pydantic v2 request/response DTOs
   - `repository.py` — Parameterized SQLAlchemy queries only (no HTTP or domain orchestration)
   - `service.py` — Business logic and transaction orchestration
2. Cross-module rules:
   - Prefer calling another module's **service** interface rather than reaching directly into its `repository.py` or mutating its ORM models.
   - `api/v1/` routes may only depend on `api/deps.py`, schemas, and services.
   - `providers/` contains **zero** database or FastAPI imports. Adapters only accept normalized provider requests and return normalized responses or typed provider errors.
   - `modules/gateway/` is the orchestration boundary combining auth context, routing, rate limiting, budgets, resilience, providers, usage, and audit logging.
   - Avoid circular imports by keeping shared domain errors in `core/exceptions.py` and shared protocols/types at the lowest layer needed.

## Layering & Typing

- Follow SOLID and dependency inversion pragmatically; do not introduce abstract base classes or factories with only a single trivial implementation unless an explicit extension seam exists (e.g. `LLMProvider`, `CircuitBreakerStore`).
- Use explicit Python type annotations everywhere (`from __future__ import annotations` where helpful, strict MyPy/Pyright compatibility).
- Prefer immutable dataclasses or frozen Pydantic models for normalized internal DTOs (e.g. `ProviderRequest`, `ProviderResponse`, `CostBreakdown`).
- Use explicit domain exceptions (`core/exceptions.py`) rather than returning `None` or magic dicts to signal errors.

## Async I/O, Transactions & Precision

- Never perform blocking HTTP (`requests`), blocking sleeps (`time.sleep`), or synchronous DB calls inside `async def` handlers/services.
- Reuse shared `httpx.AsyncClient`, SQLAlchemy `AsyncEngine`, and Redis async pools created in FastAPI lifespan.
- Close/dispose pools cleanly on shutdown.
- Keep DB transactions short: **never** hold an open PostgreSQL transaction across an external LLM HTTP call. Reserve budget in Transaction A -> call provider -> reconcile usage/attempt logs in Transaction B.
- Represent token costs and budget balances with `Decimal` (or integer micro-USD in storage) and explicit rounding rules (`ROUND_HALF_UP`).

## Error & Resilience Discipline

- Distinguish retryable errors (`429`, `502`, `503`, `504`, connection reset, timeout) from non-retryable errors (`400`, `401`, `403`, `404`, context-length exceeded, safety block).
- Apply exponential backoff with jitter and honor `Retry-After` headers up to a configured ceiling.
- Enforce an overall gateway deadline budget so retries + fallbacks cannot stall indefinitely.
