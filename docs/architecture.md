# ModelMesh Architecture

## 1. Architectural Style

ModelMesh starts as a **modular monolith** built around FastAPI (async Python), PostgreSQL (source of truth), and Redis (ephemeral coordination: rate limiting and optional shared circuit-breaker/cache state). A separate React + TypeScript administration SPA communicates exclusively with the FastAPI management API.

This choice avoids premature distributed-systems overhead (network hops, service discovery, distributed tracing gaps, duplicated schemas) while preserving strict domain boundaries so high-load components (e.g., the gateway data plane or benchmark runner) can be extracted later if justified by measured scale. See [ADR-0001](adr/0001-modular-monolith.md).

---

## 2. Proposed Final Repository Structure

```text
modelmesh/
├── .agents/
│   └── rules/
│       ├── architecture.md
│       ├── git-and-quality.md
│       └── security.md
├── .github/
│   └── workflows/                  # Phase 11: CI/CD pipelines
│       ├── ci.yml
│       └── docker.yml
├── backend/
│   ├── alembic/
│   │   ├── env.py
│   │   ├── script.py.mako
│   │   └── versions/
│   ├── alembic.ini
│   ├── Dockerfile
│   ├── pyproject.toml
│   ├── src/
│   │   └── modelmesh/
│   │       ├── __init__.py
│   │       ├── main.py             # App factory, lifespan, middleware, routers
│   │       ├── api/                # Thin HTTP transport layer
│   │       │   ├── deps.py         # DI providers (DB, Redis, auth, services)
│   │       │   ├── errors.py       # Domain exception -> safe HTTP response map
│   │       │   ├── middleware.py   # Request ID, security headers, access log
│   │       │   └── v1/
│   │       │       ├── router.py
│   │       │       ├── health.py
│   │       │       ├── chat.py     # /v1/chat/completions
│   │       │       ├── models.py   # /v1/models
│   │       │       ├── auth.py
│   │       │       ├── organizations.py
│   │       │       ├── api_keys.py
│   │       │       ├── providers.py
│   │       │       ├── routing.py
│   │       │       ├── budgets.py
│   │       │       ├── usage.py
│   │       │       ├── logs.py
│   │       │       └── benchmarks.py
│   │       ├── core/               # Cross-cutting infrastructure
│   │       │   ├── config.py       # Pydantic Settings & fail-fast validation
│   │       │   ├── exceptions.py   # Typed domain exception hierarchy
│   │       │   ├── logging.py      # Structured JSON logging + redaction
│   │       │   ├── security.py     # Argon2id, JWT, HMAC-SHA256 API key helpers
│   │       │   ├── ssrf.py         # Provider endpoint validation & SSRF guard
│   │       │   └── telemetry.py    # OpenTelemetry + Prometheus instrumentation
│   │       ├── db/
│   │       │   ├── base.py         # DeclarativeBase & shared column mixins
│   │       │   ├── session.py      # AsyncEngine & AsyncSession factory
│   │       │   └── unit_of_work.py # Explicit transaction context manager
│   │       ├── modules/            # Domain modules (models, schemas, repo, service)
│   │       │   ├── auth/
│   │       │   ├── organizations/
│   │       │   ├── api_keys/
│   │       │   ├── catalog/        # Providers, models, capabilities, pricing
│   │       │   ├── routing/        # Policy evaluation & candidate ranking
│   │       │   ├── resilience/     # Retry+backoff+jitter, circuit breaker, deadline
│   │       │   ├── rate_limit/     # Redis Lua sliding-window / token-bucket limiter
│   │       │   ├── budgets/        # Reservation & reconciliation ledger
│   │       │   ├── usage/          # Token normalization & Decimal cost calculation
│   │       │   ├── audit/          # Request logs, provider attempts, audit events
│   │       │   ├── gateway/        # Inference request orchestrator
│   │       │   └── benchmarks/     # Prompt suites, runs, evaluation metrics
│   │       ├── providers/          # Pure async LLM provider abstraction
│   │       │   ├── base.py         # Protocol + normalized req/res/error DTOs
│   │       │   ├── registry.py     # Adapter lookup & lifecycle management
│   │       │   ├── gemini.py       # Google Gemini HTTPX adapter
│   │       │   ├── openai.py       # OpenAI HTTPX adapter
│   │       │   ├── anthropic.py    # Anthropic adapter (optional later)
│   │       │   ├── ollama.py       # Local Ollama HTTPX adapter
│   │       │   └── mock.py         # Deterministic fault/latency test adapter
│   │       └── redis/
│   │           ├── client.py       # Async Redis pool & health check
│   │           └── keys.py         # Versioned namespaced key builders
│   └── tests/
│       ├── conftest.py
│       ├── unit/
│       ├── contract/               # Shared provider adapter contract tests
│       ├── integration/            # PostgreSQL + Redis backed tests
│       ├── api/                    # FastAPI endpoint tests
│       ├── security/               # Auth, IDOR, SSRF, secret-leak tests
│       ├── concurrency/            # Race-condition tests (budgets, limits, breaker)
│       └── e2e/                    # Full gateway end-to-end tests
├── frontend/
│   ├── Dockerfile
│   ├── index.html
│   ├── package.json
│   ├── tsconfig.json
│   ├── vite.config.ts
│   ├── src/
│   │   ├── app/                    # Router, QueryClient, auth context, shell layout
│   │   ├── components/             # Shared accessible UI primitives
│   │   ├── features/
│   │   │   ├── auth/
│   │   │   ├── overview/           # KPI cards & Recharts telemetry views
│   │   │   ├── organizations/
│   │   │   ├── api-keys/
│   │   │   ├── providers/
│   │   │   ├── routing/
│   │   │   ├── budgets/
│   │   │   ├── logs/               # Request + provider-attempt explorer
│   │   │   └── benchmarks/
│   │   ├── lib/                    # Fetch client, Zod schemas, formatters
│   │   └── types/
│   └── tests/
├── infra/
│   ├── docker-compose.yml
│   ├── docker-compose.prod.yml
│   ├── prometheus/
│   │   ├── prometheus.yml
│   │   └── alerts.yml
│   ├── grafana/
│   │   ├── provisioning/
│   │   │   ├── datasources/
│   │   │   └── dashboards/
│   │   └── dashboards/
│   └── otel/
│       └── otel-collector-config.yml
├── docs/
│   ├── architecture.md
│   ├── database.md
│   ├── api.md
│   ├── security.md
│   ├── development.md
│   ├── environment.md
│   ├── roadmap.md
│   ├── git-strategy.md
│   ├── risks.md
│   └── adr/
│       ├── README.md
│       ├── 0001-modular-monolith.md
│       ├── 0002-provider-abstraction-and-resilience.md
│       ├── 0003-api-key-hashing-and-auth.md
│       └── 0004-redis-rate-limiting-and-budgets.md
├── .editorconfig
├── .env.example
├── .gitattributes
├── .gitignore
├── AGENTS.md
└── README.md
```

---

## 3. High-Level System Architecture

```mermaid
flowchart LR
    Apps["Client Apps & SDKs"] -->|"Bearer mm_live_..."| Gateway["FastAPI Gateway API (/v1/*)"]
    Admins["Admin Browser"] -->|"HTTPS / SPA"| UI["React Admin Dashboard"]
    UI -->|"JWT Bearer"| Mgmt["FastAPI Management API (/api/v1/*)"]

    subgraph Monolith["ModelMesh Modular Monolith"]
        Gateway --> Orchestrator["Gateway Orchestrator"]
        Mgmt --> Services["Domain Services (RBAC, Keys, Catalog, Routing, Budgets, Benchmarks)"]
        Orchestrator --> AuthRL["API Key Auth + Redis Rate Limiter"]
        Orchestrator --> Budget["Budget Reservation & Usage Ledger"]
        Orchestrator --> Router["Routing Engine + Resilience Pipeline"]
        Router --> Adapters["Provider Adapters (HTTPX Async)"]
    end

    AuthRL --> Redis[("Redis")]
    Services --> PG[("PostgreSQL")]
    Budget --> PG
    Orchestrator --> PG
    Router -.->|"Shared breaker state (optional)"| Redis

    Adapters --> OpenAI["OpenAI API"]
    Adapters --> Gemini["Google Gemini API"]
    Adapters --> Ollama["Ollama (Local)"]
    Adapters --> Mock["Mock Provider"]
    Adapters -.-> Anthropic["Anthropic API (Optional)"]

    Monolith -->|"OTLP"| OTel["OpenTelemetry Collector"]
    Monolith -->|"/metrics"| Prom["Prometheus"]
    Prom --> Grafana["Grafana Dashboards"]
```

---

## 4. Inference Request Lifecycle

```mermaid
sequenceDiagram
    autonumber
    participant C as Client App
    participant API as FastAPI Route (/v1/chat/completions)
    participant GW as Gateway Orchestrator
    participant R as Redis
    participant DB as PostgreSQL
    participant RT as Routing & Resilience
    participant P1 as Primary Provider
    participant P2 as Fallback Provider

    C->>API: POST /v1/chat/completions (API Key)
    API->>GW: Normalized ChatRequest + RequestContext
    GW->>DB: Resolve & verify hashed API key + org/user status
    GW->>R: Atomic RPM & estimated TPM rate-limit check
    alt Rate limit exceeded
        R-->>GW: Denied + retry_after
        GW-->>C: 429 Too Many Requests
    end
    GW->>DB: Tx A: Reserve estimated max cost against org & user budgets
    alt Budget insufficient
        DB-->>GW: InsufficientBudgetError
        GW-->>C: 402 / 429 Budget Exceeded
    end
    GW->>RT: Select ordered candidate models (policy + health + breaker)
    RT->>P1: Attempt 1 (timeout bounded)
    P1-->>RT: Retryable 503 error
    RT->>RT: Backoff with jitter, evaluate retry budget & breaker
    RT->>P1: Attempt 2 (retry)
    P1-->>RT: Timeout (circuit opens on threshold)
    RT->>P2: Attempt 3 (automatic fallback)
    P2-->>RT: 200 OK + normalized tokens/usage
    RT-->>GW: Normalized response + all attempt records
    GW->>DB: Tx B: Reconcile actual cost, release reserve diff, write request & attempt logs
    GW->>R: Reconcile actual TPM consumption
    GW-->>API: Normalized ChatCompletionResponse + headers
    API-->>C: 200 OK (X-Request-Id, X-ModelMesh-Provider, X-ModelMesh-Fallback)
```

> **Critical transaction invariant**: No PostgreSQL transaction is held open across outbound HTTP calls to LLM providers. Reservation (`Tx A`) and reconciliation (`Tx B`) are separate, short transactions. See [ADR-0004](adr/0004-redis-rate-limiting-and-budgets.md).

---

## 5. Module Dependency Rules

| Layer | May Import From | Must NOT Import From |
| --- | --- | --- |
| `core/` | stdlib, third-party config/logging/crypto libs | `api/`, `modules/`, `providers/`, `db/` |
| `providers/` | `core/exceptions.py`, `core/ssrf.py`, `httpx`, `pydantic` | `api/`, `db/`, `modules/` |
| `db/`, `redis/` | `core/config.py`, `core/exceptions.py` | `api/`, `modules/*/service.py` |
| `modules/*/repository.py` | `db/`, own `models.py`, `core/exceptions.py` | `api/`, `providers/`, other module repositories |
| `modules/*/service.py` | own `repository.py`/`schemas.py`, other module `service.py` interfaces, `core/` | `api/` (FastAPI Request/Response objects) |
| `modules/gateway/` | domain services, `providers/registry.py`, `core/` | `api/v1/` |
| `api/` | `api/deps.py`, `core/`, module `schemas.py` and `service.py` | `modules/*/repository.py`, `providers/*.py` directly |

---

## 6. Routing & Resilience Pipeline

1. **Candidate Selection (`modules/routing/`)**
   - Resolve logical model alias or routing policy for the caller's organization.
   - Supported strategies: `priority` (ordered list), `weighted` (percentage split), `cost_optimized` (cheapest eligible model), `latency_aware` (lowest recent EWMA latency), and `explicit` (pinned `provider/model`).
   - Filter out disabled models, unsupported capabilities (e.g., JSON mode / tool calling if requested), and models whose circuit breaker is `OPEN`.
2. **Retry Policy (`modules/resilience/`)**
   - Retry only transient failures (`429`, `502`, `503`, `504`, timeout, transient connection error).
   - Full jitter exponential backoff: `sleep = random(0, min(max_delay, base_delay * 2^attempt))`.
   - Respect `Retry-After` header capped by remaining request deadline.
   - Never retry non-retryable client/policy errors (`400`, `401`, `403`, `404`, invalid schema, content filter).
3. **Circuit Breaker (`modules/resilience/`)**
   - Scoped per `(provider_id, model_id)`.
   - States: `CLOSED` -> `OPEN` (after `N` consecutive retryable failures or failure rate threshold in window) -> `HALF_OPEN` (after recovery timeout, allows limited probes) -> `CLOSED` or back to `OPEN`.
   - Abstracted behind a `CircuitBreakerStore` protocol (in-memory for unit tests / single worker, Redis-backed for multi-worker consistency).
4. **Automatic Fallback**
   - When retries exhaust or a breaker is open for candidate `i`, advance to candidate `i+1` while remaining request deadline allows.
   - Record **every** attempt (`attempt_number`, provider, model, latency, error class, status code, retry/fallback reason) for observability and debugging.

See [ADR-0002](adr/0002-provider-abstraction-and-resilience.md) for rationale and trade-offs.

---

## 7. Observability Architecture

- **Logs**: Structured JSON via `structlog`/stdlib logging with `request_id`, `trace_id`, `org_id`, `api_key_id`, `provider`, `model`, `latency_ms`, and strict secret/prompt redaction.
- **Traces**: OpenTelemetry spans wrapping HTTP ingress, API key auth, rate limiting, budget reserve/reconcile, routing decision, each provider attempt, and DB operations.
- **Metrics**: Prometheus counters & histograms exposed at `/metrics` (separate internal port or protected path in production):
  - `modelmesh_requests_total{org_id, model, provider, status, fallback}`
  - `modelmesh_request_duration_seconds{provider, model}`
  - `modelmesh_provider_attempts_total{provider, model, outcome, error_class}`
  - `modelmesh_provider_retries_total{provider, model}`
  - `modelmesh_circuit_breaker_state{provider, model}`
  - `modelmesh_rate_limit_hits_total{scope}`
  - `modelmesh_tokens_total{provider, model, direction}`
  - `modelmesh_cost_micro_usd_total{org_id, provider, model}`
  - `modelmesh_budget_rejections_total{scope}`
  > Note: Cardinality guardrail — high-cardinality labels like `user_id` or `api_key_id` are **never** emitted as Prometheus labels; in production, `org_id` cardinality should also be monitored or replaced by coarse tiers if tenant count grows large.
