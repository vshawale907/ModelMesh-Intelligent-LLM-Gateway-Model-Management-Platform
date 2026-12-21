# ModelMesh – Intelligent LLM Gateway & Model Management Platform

> **Status: Phase 0 (Foundation & Architecture Complete)**  
> Application code, containers, CI workflows, and tests are intentionally not implemented yet. Follow the phase-wise plan in [docs/roadmap.md](docs/roadmap.md).

ModelMesh is a portfolio-grade, centralized LLM gateway and model management platform built as a **modular monolith**. It gives multiple applications and developer teams a single, unified, secure API to route requests across LLM providers with resilience, governance, cost accounting, benchmarking, and full observability.

---

## Core Capabilities (Planned)

- **Unified LLM API**: Single OpenAI-compatible inference surface (`/v1/chat/completions`, `/v1/models`) backed by a normalized async provider abstraction.
- **Multi-Provider Support**: Google Gemini, OpenAI, local Ollama, deterministic Mock provider (for fault/contract testing), and Anthropic (optional later phase).
- **Intelligent Routing & Resilience**: Priority, weighted, cost-optimized, and latency-aware routing policies; retries with exponential backoff + jitter; circuit breakers; automatic fallback chains.
- **Identity, Multi-Tenancy & Security**: Users, organizations, org-scoped RBAC, hashed developer API keys (prefix + HMAC-SHA256), SSRF protection on provider URLs, strict secret handling.
- **Traffic Control & Cost Governance**: Redis atomic rate limiting (RPM/TPM), `Decimal`-precision token/cost tracking, pre-flight budget reservations and post-flight reconciliation for users and organizations.
- **Auditability & Observability**: Request and per-attempt provider logging (with prompt/response redaction defaults), OpenTelemetry traces, Prometheus metrics, and provisioned Grafana dashboards.
- **Benchmarking & Evaluation**: Repeatable prompt suites, latency/error/cost comparisons across models, and evaluation runs.
- **Administration Dashboard**: React + TypeScript + Vite + Tailwind + TanStack Query + Zod + Recharts console.

---

## Technology Stack

| Layer | Technologies |
| --- | --- |
| **Backend** | Python 3.12 (target runtime), FastAPI, Pydantic v2, SQLAlchemy 2.x (async), PostgreSQL, Alembic, Redis, HTTPX |
| **Quality & Testing** | Pytest, Ruff, MyPy (or Pyright), contract/integration/security/concurrency/E2E suites |
| **LLM Providers** | Google Gemini, OpenAI, Ollama, Mock provider, Anthropic (optional later) |
| **Frontend** | React, TypeScript, Vite, Tailwind CSS, React Router, TanStack Query, Zod, Recharts |
| **Observability** | OpenTelemetry, Prometheus, Grafana |
| **Infrastructure** | Docker, Docker Compose, GitHub Actions |

---

## Repository Structure

```text
modelmesh/
├── .agents/rules/       # Workspace rules enforced by AI coding agents
├── backend/             # FastAPI modular monolith, Alembic migrations, tests (Phase 1+)
├── frontend/            # React + TypeScript admin dashboard (Phase 10+)
├── infra/               # Docker Compose, Prometheus, Grafana, OTel configs (Phase 1/8/11)
├── docs/                # Architecture, DB ER diagram, API, security, roadmap, ADRs
├── .editorconfig
├── .env.example
├── .gitattributes
├── .gitignore
├── AGENTS.md
└── README.md
```

See [docs/architecture.md](docs/architecture.md) for the full target folder tree, module boundaries, and request lifecycle diagrams.

---

## Documentation Index

| Document | Purpose |
| --- | --- |
| [AGENTS.md](AGENTS.md) | Engineering rules and workflow contract for coding agents |
| [docs/architecture.md](docs/architecture.md) | Modular monolith design, target structure, request flow, resilience pipeline |
| [docs/database.md](docs/database.md) | PostgreSQL ER diagram, tables, indexing, transaction rules, Alembic conventions |
| [docs/api.md](docs/api.md) | Planned gateway & management API endpoints, auth, error contract, headers |
| [docs/security.md](docs/security.md) | Threat model, OWASP API Top 10 mapping, API key hashing, SSRF, RBAC |
| [docs/development.md](docs/development.md) | Local setup, detected toolchain notes, planned commands, troubleshooting |
| [docs/environment.md](docs/environment.md) | Environment variable reference, defaults, and sensitivity classifications |
| [docs/roadmap.md](docs/roadmap.md) | Phase 0–12 implementation plan with dependencies and acceptance criteria |
| [docs/git-strategy.md](docs/git-strategy.md) | Branching, Conventional Commits policy, commit budget, review rules |
| [docs/risks.md](docs/risks.md) | Architectural, security, cost, and operational risk register |
| [docs/adr/README.md](docs/adr/README.md) | Architecture Decision Records (ADRs) |

---

## Local Quick Start

> Application runtime files are scheduled for **Phase 1** (backend skeleton + PostgreSQL/Redis Compose).

Today (Phase 0), inspect the baseline configuration and copy `.env.example` when ready:

```powershell
Copy-Item .env.example .env
```

Never commit `.env`. See [docs/development.md](docs/development.md) for local toolchain observations (note: Python 3.11, 3.13, and 3.14 are currently installed on this workstation; Python 3.12 is the target Docker/CI runtime).

---

## Engineering Principles

- **Modular monolith first**: Clear domain boundaries without premature microservices.
- **Thin API routes**: Zero business logic inside FastAPI route handlers.
- **Async I/O end to end**: Non-blocking HTTPX, SQLAlchemy async, and Redis async clients.
- **Explicit security & honesty**: Never hardcode secrets, never fake commits, never claim features work without running tests.

---

## License

TBD (to be finalized before public release).
