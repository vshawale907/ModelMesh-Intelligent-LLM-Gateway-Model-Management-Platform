# Phase-Wise Implementation Roadmap & Acceptance Criteria

ModelMesh is built incrementally across **13 phases (0–12)**. Every phase ends with a runnable, tested codebase and an explicit approval gate before the next phase begins.

Commit estimates reflect realistic, atomic engineering work — **never** padded or manufactured.

| Phase | Title | Depends On | Est. Commits | Status |
| --- | --- | --- | --- | --- |
| 0 | Foundation, Governance & Architecture | — | 3–5 | **In Review** |
| 1 | Backend Skeleton, Config & Local Infrastructure | 0 | 12–16 | Pending |
| 2 | Database Layer, Domain Schema & Alembic Migrations | 1 | 15–20 | Pending |
| 3 | Identity, Organizations, RBAC & API Keys | 2 | 18–22 | Pending |
| 4 | Unified Provider Abstraction & Adapters | 1, 2 | 18–22 | Pending |
| 5 | Core Gateway Endpoint & Request/Attempt Logging | 3, 4 | 14–18 | Pending |
| 6 | Routing Engine & Resilience Pipeline | 5 | 18–22 | Pending |
| 7 | Redis Rate Limiting, Cost Tracking & Budgets | 5, 6 | 18–22 | Pending |
| 8 | Observability (OpenTelemetry, Prometheus, Grafana) | 5, 6, 7 | 14–18 | Pending |
| 9 | Model Benchmarking & Evaluation Engine | 4, 5, 7 | 14–18 | Pending |
| 10 | React Administration Dashboard | 3, 6, 7, 8, 9 | 25–32 | Pending |
| 11 | Hardening, CI/CD, Containerization & Prod Readiness | 1–10 | 16–22 | Pending |
| 12 | Optional Enhancements (Anthropic, Streaming, Polish) | 11 | 10–15 | Pending |

**Estimated Total**: ~195–252 genuine commits (target band: 170–235, up to 250–300 if justified by real engineering work).

---

## Phase 0 — Foundation, Governance & Architecture
**Deliverables**: Git init, `.gitignore`, `.editorconfig`, `.gitattributes`, `.env.example`, `README.md`, `AGENTS.md`, `.agents/rules/`, `docs/` (architecture, ER diagram, API, security, development, environment, roadmap, git strategy, risks), ADRs `0001`–`0004`.

**Acceptance Criteria**:
- [x] Empty repository inspected and local toolchain versions documented honestly.
- [x] Final repository structure, modular monolith boundaries, and request lifecycle diagrams documented.
- [x] Security posture mapped to OWASP API Security Top 10.
- [x] `AGENTS.md` and workspace rules created and concise (well under size caps).
- [x] No premature application code or fake/empty scaffolding created.
- [ ] User reviews and approves Phase 0 before Phase 1 begins.

---

## Phase 1 — Backend Skeleton, Config & Local Infrastructure
**Deliverables**: `backend/pyproject.toml`, Ruff/MyPy/Pytest configuration, `core/config.py`, `core/exceptions.py`, `core/logging.py` (JSON + redaction), `api/errors.py`, `api/middleware.py`, `main.py` app factory, `/health/live`, `/health/ready`, `infra/docker-compose.yml` (PostgreSQL + Redis).

**Acceptance Criteria**:
- [ ] `ruff format --check`, `ruff check`, `mypy`, and `pytest` pass cleanly.
- [ ] App fails fast on missing/weak secrets when `APP_ENV=production`.
- [ ] Redaction unit tests confirm auth headers/secrets never appear in logs.
- [ ] `/health/live` returns `200`; `/health/ready` verifies live DB/Redis connectivity (or returns `503` when down).
- [ ] Unhandled exceptions return safe error envelopes with `X-Request-Id` and zero stack trace leaks.

---

## Phase 2 — Database Layer, Domain Schema & Alembic Migrations
**Deliverables**: `db/base.py`, `db/session.py`, `db/unit_of_work.py`, ORM models across domain modules matching `docs/database.md`, Alembic config & initial migration(s), idempotent dev seed script (providers, models, mock defaults).

**Acceptance Criteria**:
- [ ] `alembic upgrade head`, `alembic downgrade base`, and re-upgrade succeed cleanly against real PostgreSQL.
- [ ] All constraints, unique indexes, check constraints (`>= 0` budgets), and FK cascades match `docs/database.md`.
- [ ] Seed script is idempotent (running twice produces identical row counts).
- [ ] DB integration tests verify transactional rollback and unique/check constraint enforcement.

---

## Phase 3 — Identity, Organizations, RBAC & API Keys
**Deliverables**: `modules/auth/`, `modules/organizations/`, `modules/api_keys/`, `modules/audit/` (audit events), `core/security.py`, management routes for auth, orgs, memberships, API keys, and audit logs.

**Acceptance Criteria**:
- [ ] Passwords hashed with Argon2id; JWT access + refresh rotation + logout verified.
- [ ] Org-scoped RBAC matrix (`owner`, `admin`, `developer`, `viewer`, `platform_admin`) enforced on every route.
- [ ] API keys generated with CSPRNG, stored strictly as prefix + HMAC-SHA256 hash, compared in constant time, shown plaintext **once**.
- [ ] Key expiration, revocation, and rotation tested end to end.
- [ ] Negative security tests prove User A in Org 1 cannot read/modify Org 2 resources (BOLA/IDOR returns `403`/`404`).

---

## Phase 4 — Unified Provider Abstraction & Adapters
**Deliverables**: `providers/base.py`, `providers/registry.py`, `core/ssrf.py`, `providers/mock.py`, `providers/openai.py`, `providers/gemini.py`, `providers/ollama.py`, shared provider contract test suite.

**Acceptance Criteria**:
- [ ] Zero FastAPI/DB imports inside `providers/`.
- [ ] Normalized request, response, token usage, and error taxonomy (`retryable` vs `fatal`) defined.
- [ ] SSRF validator blocks private/link-local/metadata IPs, invalid schemes, and unsafe redirects (tested thoroughly).
- [ ] Mock provider supports deterministic success, latency, `429`, `5xx`, timeout, and malformed-payload modes.
- [ ] OpenAI, Gemini, and Ollama adapters pass contract tests using mocked HTTPX transports (zero flaky live calls in CI).

---

## Phase 5 — Core Gateway Endpoint & Request/Attempt Logging
**Deliverables**: `modules/gateway/`, `modules/audit/` (request & attempt logging), `api/v1/chat.py` (`/v1/chat/completions`), `api/v1/models.py` (`/v1/models`), OpenAI-compatible DTOs and headers.

**Acceptance Criteria**:
- [ ] Authenticated API key can call `POST /v1/chat/completions` and `GET /v1/models` against Mock provider.
- [ ] Invalid, expired, or revoked API keys return safe `401` responses.
- [ ] Every gateway call writes a `gateway_requests` row and ordered `provider_attempts` rows.
- [ ] Prompt/response bodies are **not** stored when `LOG_PROMPT_CONTENT=false` / `LOG_RESPONSE_CONTENT=false`.
- [ ] `X-Request-Id`, `X-ModelMesh-Provider`, `X-ModelMesh-Model`, and `X-ModelMesh-Attempts` headers verified.

---

## Phase 6 — Routing Engine & Resilience Pipeline
**Deliverables**: `modules/routing/` (priority, weighted, cost-optimized, latency-aware, explicit strategies), `modules/resilience/` (exponential backoff + full jitter, `Retry-After` handling, deadline budget, circuit breaker with in-memory & Redis store), routing policy management APIs.

**Acceptance Criteria**:
- [ ] All routing strategies select expected candidates deterministically in unit tests.
- [ ] Transient failures (`429`, `502`, `503`, `504`, timeout) trigger bounded retry with jitter; non-retryable errors (`400`, `401`, `403`) do not retry.
- [ ] Circuit breaker transitions `CLOSED -> OPEN -> HALF_OPEN -> CLOSED` accurately under fault injection.
- [ ] Automatic fallback succeeds when primary exhausts retries or circuit is `OPEN`; `X-ModelMesh-Fallback: true` returned and every attempt logged.
- [ ] Concurrency tests verify breaker state integrity under parallel requests.

---

## Phase 7 — Redis Rate Limiting, Cost Tracking & Budgets
**Deliverables**: `redis/client.py`, `redis/keys.py`, `modules/rate_limit/` (atomic Lua RPM/TPM limiter), `modules/usage/` (`Decimal`/micro-USD calculator & ledger), `modules/budgets/` (pre-flight reserve + post-flight reconcile + stale-reservation reaper), usage & budget APIs.

**Acceptance Criteria**:
- [ ] RPM and TPM limits enforced atomically via Redis Lua scripts; exceeded requests return `429` + `Retry-After` + rate-limit headers.
- [ ] Cost calculation uses `Decimal` / integer micro-USD with zero floating-point drift (verified with sub-cent pricing cases).
- [ ] Pre-flight reservation (`Tx A`) never held across outbound provider HTTP call; post-flight reconciliation (`Tx B`) settles actual cost accurately.
- [ ] Concurrent request storm against a hard budget **never** overspends beyond the limit.
- [ ] Usage summary and timeseries APIs enforce org isolation and date window bounds.

---

## Phase 8 — Observability (OpenTelemetry, Prometheus & Grafana)
**Deliverables**: `core/telemetry.py`, `/metrics` endpoint, OpenTelemetry spans & context propagation, `infra/otel/`, `infra/prometheus/` (scrape config + alert rules), `infra/grafana/` (provisioned datasources + gateway dashboard JSON).

**Acceptance Criteria**:
- [ ] `/metrics` exposes all core counters/histograms/gauges with bounded label cardinality (no `api_key_id`/`user_id` labels).
- [ ] Trace IDs correlate across FastAPI ingress, gateway orchestrator, provider attempts, and structured logs.
- [ ] Alert rules validate cleanly (`promtool` when available) for high error rate, breaker open, elevated fallback rate, and budget rejections.
- [ ] Grafana auto-provisions the ModelMesh dashboard under the Docker Compose `observability` profile.

---

## Phase 9 — Model Benchmarking & Evaluation Engine
**Deliverables**: `modules/benchmarks/` (prompt suites, runs, evaluation runner, comparison aggregation), benchmark API routes, deterministic tests using Mock provider.

**Acceptance Criteria**:
- [ ] Users can create prompt suites and trigger runs across multiple enabled models.
- [ ] Results record latency, error rate, token counts, and micro-USD cost per prompt and model.
- [ ] Side-by-side comparison endpoint returns ranked summaries per model.
- [ ] Org isolation enforced on suites, runs, and results.

---

## Phase 10 — React Administration Dashboard
**Deliverables**: `frontend/` app scaffold (Vite, React, TypeScript, Tailwind, React Router, TanStack Query, Zod, Recharts), pages for Auth, Overview, Organizations/Members, API Keys, Providers/Models, Routing Policies, Budgets, Request/Attempt Logs, and Benchmarks; frontend tests.

**Acceptance Criteria**:
- [ ] Strict TypeScript (`tsc --noEmit`), ESLint, unit/component tests, and `vite build` all pass.
- [ ] Zod validates API responses at runtime boundary; TanStack Query handles caching, retries, and invalidation.
- [ ] Plaintext API key modal displays newly created key **once** with copy button and clear warning.
- [ ] Zero provider secrets exist in frontend code, network calls, or `VITE_*` env vars.
- [ ] Responsive, accessible UI states (loading, empty, error, permission-denied) verified on every view.

---

## Phase 11 — Hardening, CI/CD, Containerization & Prod Readiness
**Deliverables**: Multi-stage non-root Dockerfiles (`backend/`, `frontend/`), full `infra/docker-compose.yml` & `docker-compose.prod.yml`, `.github/workflows/ci.yml` & `docker.yml`, OWASP security regression check, dependency audits, smoke/E2E script.

**Acceptance Criteria**:
- [ ] Full stack boots cleanly via Docker Compose from a clean `.env` (using Mock provider by default).
- [ ] GitHub Actions runs Ruff, MyPy, Pytest (with Postgres + Redis services), frontend checks, Docker builds, and security scans.
- [ ] Containers run as non-root users with minimal base images and health checks.
- [ ] End-to-end smoke flow verified: register -> org -> API key -> routing policy -> budget -> gateway completion with fallback -> inspect logs/metrics.

---

## Phase 12 — Optional Enhancements & Portfolio Polish
**Deliverables** (scoped as approved after Phase 11):
- Optional Anthropic provider adapter passing the shared contract test suite.
- Optional SSE streaming support (`stream: true`) with accurate final token accounting.
- Architecture walkthrough screenshots/demo guide and final documentation audit.

**Acceptance Criteria**:
- [ ] Each optional feature meets the same security, typing, contract, and test standards as core phases.
- [ ] All documentation accurately reflects implemented behavior (zero stale "planned" or broken claims).
