# AGENTS.md — ModelMesh Engineering Contract

This file defines mandatory operating instructions for AI coding agents working in the `modelmesh` repository.

## Project Context

- **Name**: ModelMesh – Intelligent LLM Gateway & Model Management Platform
- **Architecture**: Modular monolith (`backend/` FastAPI + PostgreSQL + Redis, `frontend/` React + TypeScript + Vite)
- **Current Stage**: Phase 0 (Foundation & Documentation). Do not start Phase 1+ until explicitly approved.
- **Source of Truth**: Read the relevant document under `docs/` before implementing a feature or changing a contract.

## Technology Stack (Locked)

Do not silently substitute or remove stack components. Ask before proposing changes.

- **Backend**: Python 3.12 (target Docker/CI; verify local compatibility), FastAPI, Pydantic v2, SQLAlchemy 2.x (async), PostgreSQL, Alembic, Redis, HTTPX, Pytest, Ruff, MyPy (or Pyright).
- **Providers**: Google Gemini, OpenAI, Ollama, Mock provider, Anthropic (optional later).
- **Frontend**: React, TypeScript, Vite, Tailwind CSS, React Router, TanStack Query, Zod, Recharts.
- **Observability**: OpenTelemetry, Prometheus, Grafana.
- **Infrastructure**: Docker, Docker Compose, GitHub Actions.

## Non-Negotiable Architecture Rules

1. Keep the system a **modular monolith** under `backend/src/modelmesh/modules/`.
2. **Thin API routes only**: `api/v1/*.py` validates inputs, resolves dependencies, invokes a service, and maps responses. No SQL queries, provider calls, or business rules inside routes.
3. Use **dependency injection** (`api/deps.py`) and **repository/service layers** where they add clarity. Avoid speculative abstractions.
4. All outbound LLM calls and database/Redis operations must use **async I/O**.
5. Wrap multi-write state changes in explicit **SQLAlchemy transactions** (Unit of Work pattern).
6. Manage all schema changes exclusively via **Alembic** migrations. Never auto-create production tables with `Base.metadata.create_all()`.
7. All monetary/cost math must use `Decimal` (or integer micro-units in DB), never binary `float`.
8. Follow `.agents/rules/architecture.md`, `.agents/rules/security.md`, and `.agents/rules/git-and-quality.md`.

## Security Baseline

- Never hardcode API keys, tokens, or secrets; never commit `.env` files.
- Always hash developer API keys before storage; return the plaintext secret only once at creation.
- Never expose provider credentials to frontend clients or logs.
- Enforce organization-level authorization on every tenant-scoped endpoint (prevent IDOR/BOLA).
- Validate custom/self-hosted provider URLs against SSRF rules (`core/ssrf.py`).
- Default `LOG_PROMPT_CONTENT=false` and `LOG_RESPONSE_CONTENT=false`.
- Return safe, structured error envelopes to clients; keep internal tracebacks in logs only.

## Working Protocol

1. **Work phase by phase** per `docs/roadmap.md`. Do not build the entire platform in one shot.
2. **Inspect before editing**: Read existing code/docs before modifying or overwriting anything.
3. **Explain major architectural decisions** and record lasting decisions as ADRs in `docs/adr/`.
4. **No phantom progress**: Never claim a feature, test, or check passes unless you actually executed it in the current state and observed the result. Report failures and incomplete work honestly.
5. **Approval gates**: Ask before destructive operations, external deployments, rewriting Git history, or secret-sensitive actions.
6. **Keep the repo clean**: No dead scaffolding, no unused packages, no empty placeholder files to inflate commit counts.

## Git & Task Completion Protocol

- Use Conventional Commits: `feat`, `fix`, `refactor`, `test`, `docs`, `chore`, `ci`, `build`, `perf`.
- Never manufacture commits or split trivial edits artificially.
- Never amend or rewrite published history without explicit permission.
- At the end of every completed logical task, report:
  1. Changed/created files.
  2. Implementation summary and key decisions.
  3. Tests, linting, and typing commands executed (and exact outcomes, or why not yet applicable).
  4. Any failures, risks, or incomplete items.
  5. Git status and proposed Conventional Commit message.
