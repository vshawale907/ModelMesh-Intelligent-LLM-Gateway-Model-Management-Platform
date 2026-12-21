# ModelMesh – Intelligent LLM Gateway & Model Management Platform

ModelMesh is a portfolio-grade, centralized LLM gateway and model management platform built as a **modular monolith** with FastAPI, PostgreSQL, Redis, SQLAlchemy 2.x, Alembic, React + TypeScript, OpenTelemetry, Prometheus, and Grafana.

> **Status: Public Release Candidate (`v1.0.0-rc`)**  
> Check [docs/release-checklist.md](docs/release-checklist.md) and [docs/architecture-review.md](docs/architecture-review.md) for the exact, honest verification status and remaining technical debt.

---

## Problem Statement

Modern teams integrating multiple LLM providers (OpenAI, Google Gemini, local Ollama) quickly run into scattered API keys, vendor lock-in, inconsistent timeouts and error handling, runaway token spend, missing fallback resilience, and zero unified observability.

ModelMesh solves this by centralizing provider communication, **deterministic policy-driven routing**, **resilience** (retries with jitter, circuit breakers, automatic fallback), **multi-tenant security**, **rate limiting**, **atomic budget enforcement**, **observability**, and **deterministic benchmarking** behind one clean architecture.

---

## Key Features

- **Unified Async Provider Layer (`providers/`)**: Zero-SDK `httpx.AsyncClient` adapters for **OpenAI** (JSON + SSE streaming), **Anthropic** Messages API (`x-api-key`, JSON + SSE streaming), **Google Gemini** (`x-goog-api-key` header auth, JSON + SSE streaming), **Ollama** (JSON + NDJSON streaming), and a deterministic **MockProvider** (`success`, `timeout`, `429`, `500`, `401`, `malformed`, SSE streaming).
- **Public OpenAI-Compatible Data Plane (`/v1`)**: `GET /v1/models` and `POST /v1/chat/completions` authenticated with Bearer `mm_live_*` API keys, supporting `Idempotency-Key` Redis deduplication, per-key `allowed_models`, RPM/TPM rate limiting, atomic budget reservation/settlement, and `stream: true` SSE responses.
- **Deterministic Routing & Resilience**: `explicit`, `auto`, `task_based`, `cost_aware`, `latency_aware`, and `health_aware` policies; capability, context-window, org-permission, `Decimal` budget, and breaker gates; configurable fallback chains; bounded exponential backoff + full jitter + `Retry-After`; per-`(provider, model)` `CLOSED → OPEN → HALF_OPEN` circuit breaker with `DISTRIBUTED_RESILIENCE_BACKEND=memory|redis` (`ResilienceCoordinator` backed by atomic Redis Lua scripts).
- **Security & Multi-Tenancy (OWASP API Top 10)**: Argon2id password hashing with dummy timing shield, password policy, Redis login throttling, JWT access/refresh rotation & JTI revocation, org-scoped RBAC (`viewer < developer < admin < owner`), HMAC-SHA256 hashed developer API keys (shown once, constant-time verify, rotation, expiration, revocation, per-key `allowed_models`), SSRF URL guard, recursive log redaction, HSTS/security headers.
- **Request Control & Cost Governance**: Atomic multi-bucket Redis **Lua token bucket** limiter (org/user/API-key RPM & TPM), versioned `PricingCatalog` (zero hardcoded pricing in adapters), exact `Decimal` / integer `micro_usd` cost math, two-phase atomic budget reservation/settlement/release/reaper.
- **Observability & Benchmarking**: Correlated OpenTelemetry spans (`gateway.request`, `routing.select`, `provider.attempt`, `db.*`, `redis.*`), bounded-cardinality Prometheus `/metrics`, alert rules, auto-provisioned Grafana dashboard, and deterministic benchmark evaluators (`exact_match`, `keyword_coverage`, `json_keys`, `regex`, `classification`).
- **Admin Dashboard & Developer Playground (`frontend/`)**: 13 real React + TypeScript strict lazy-loaded pages (Login, Register, Overview, Providers, Models, Routing, API Keys, Budgets, Usage Analytics, Benchmarks, Request History, Request Detail, Developer Playground, Org Settings) connected strictly to real backend APIs — zero fake analytics.
- **CI/CD & Containerization**: Non-root multi-stage Dockerfiles, dev & hardened prod Docker Compose, GitHub Actions CI (Ruff, MyPy, Alembic migrations, Pytest, Vitest, Vite build, Gitleaks secret scan, Docker builds).

---

## Architecture Diagram

```mermaid
flowchart LR
    UI["React + TS Admin Dashboard"] -->|"JWT Bearer"| API["FastAPI Modular Monolith"]
    Apps["Developer Apps"] -->|"Bearer mm_live_..."| API

    subgraph Core["ModelMesh Backend"]
        API --> Auth["Auth / RBAC / API Keys"]
        API --> RL["Redis Lua Token Bucket"]
        API --> Budget["Two-Phase Budget Ledger"]
        API --> GW["Gateway Orchestrator"]
        GW --> Route["Routing Engine + Resilience"]
        Route --> Adapters["Async HTTPX Provider Adapters"]
    end

    Auth --> PG[("PostgreSQL 16")]
    Budget --> PG
    RL --> Redis[("Redis 7")]
    Adapters --> OpenAI["OpenAI"]
    Adapters --> Anthropic["Anthropic"]
    Adapters --> Gemini["Google Gemini"]
    Adapters --> Ollama["Ollama (Local)"]
    Adapters --> Mock["Mock Provider"]
    Core -->|"OTLP"| OTel["OTel Collector"]
    Core -->|"/metrics"| Prom["Prometheus"]
    Prom --> Grafana["Grafana"]
```

See [docs/architecture.md](docs/architecture.md) and [docs/database.md](docs/database.md) for the full module dependency table, request sequence diagram, and complete PostgreSQL ER diagram.

---

## Technology Stack

| Layer | Technologies |
| --- | --- |
| **Backend** | Python 3.12 (Docker/CI; `>=3.11,<3.14`), FastAPI, Pydantic v2, SQLAlchemy 2.x (async), PostgreSQL 16, Alembic, Redis 7, HTTPX, Argon2id, PyJWT |
| **Quality** | Pytest, Ruff, strict MyPy, Vitest, React Testing Library, Gitleaks |
| **Providers** | OpenAI, Anthropic, Google Gemini, Ollama, MockProvider |
| **Frontend** | React 19, TypeScript (strict), Vite, Tailwind CSS, React Router, TanStack Query, Zod, Recharts |
| **Observability** | OpenTelemetry, Prometheus, Grafana |
| **Infrastructure** | Docker, Docker Compose, GitHub Actions |

---

## API Examples

```bash
# 1. Health & readiness
curl http://localhost:8000/health/live
curl http://localhost:8000/health/ready

# 2. Register & login
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d '{"full_name":"Ada Lovelace","email":"ada@acme.dev","password":"StrongPassword!2026"}'

curl -X POST http://localhost:8000/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"ada@acme.dev","password":"StrongPassword!2026"}'

# 3. Create an organization (with Bearer access token)
curl -X POST http://localhost:8000/api/v1/orgs \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"name":"Acme Labs","slug":"acme-labs"}'

# 4. Run a routed completion from the Playground API
curl -X POST http://localhost:8000/api/v1/orgs/$ORG_ID/playground/chat \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"mode":"auto","prompt":"Explain circuit breakers in 2 sentences."}'
```

---

## Dashboard Screenshots

> Live screenshots are intentionally omitted until captured from a running Docker Compose session (no fabricated mockups). Run the Docker Compose stack below and open `http://localhost:8080` (or `http://localhost:5173` in dev) to view all 12 screens.

---

## Local Development Setup

```powershell
# Environment template
Copy-Item .env.example .env

# Backend
cd backend
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\uvicorn.exe modelmesh.main:app --reload --port 8000

# Frontend (separate terminal)
cd frontend
npm install
npm run dev
```

## Docker Compose Setup

```bash
# Development stack (PostgreSQL + Redis + Backend)
docker compose -f infra/docker-compose.yml up -d --build
docker compose -f infra/docker-compose.yml exec backend alembic upgrade head
docker compose -f infra/docker-compose.yml exec backend python -m modelmesh.cli.seed

# Include OpenTelemetry Collector + Prometheus + Grafana
docker compose -f infra/docker-compose.yml --profile observability up -d
```

For production deployment, see [docs/deployment.md](docs/deployment.md) and `infra/docker-compose.prod.yml`.

---

## Testing Instructions

```powershell
# Backend
cd backend
.\.venv\Scripts\ruff.exe format --check src tests alembic
.\.venv\Scripts\ruff.exe check src tests alembic
.\.venv\Scripts\mypy.exe src tests
.\.venv\Scripts\pytest.exe -v

# Frontend
cd frontend
npm run typecheck
npm test
npm run build
```

---

## Known Limitations & Honest Notes

- Routing is **deterministic rule- and policy-driven** (not dynamic AI/ML routing).
- Benchmark evaluators are **deterministic** — ModelMesh does not treat LLM-as-a-judge outputs as ground truth.
- Local workstation verification skipped live Docker/PostgreSQL/Redis execution because Docker Desktop was stopped; GitHub Actions CI runs those live against Postgres 16 and Redis 7 service containers.
- Public API-key-authenticated `/v1/chat/completions` HTTP route, Redis-backed shared circuit breakers, persistent idempotency deduplication, and Recharts v3 upgrade are tracked in [docs/architecture-review.md](docs/architecture-review.md).

---

## Documentation Index

- [AGENTS.md](AGENTS.md)
- [docs/architecture.md](docs/architecture.md)
- [docs/database.md](docs/database.md)
- [docs/api.md](docs/api.md)
- [docs/security.md](docs/security.md)
- [docs/routing-and-reliability.md](docs/routing-and-reliability.md)
- [docs/observability-and-evaluation.md](docs/observability-and-evaluation.md)
- [docs/deployment.md](docs/deployment.md)
- [docs/environment.md](docs/environment.md)
- [docs/roadmap.md](docs/roadmap.md)
- [docs/git-strategy.md](docs/git-strategy.md)
- [docs/risks.md](docs/risks.md)
- [docs/release-checklist.md](docs/release-checklist.md)
- [docs/architecture-review.md](docs/architecture-review.md)
- [docs/adr/README.md](docs/adr/README.md)
