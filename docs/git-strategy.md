# Git Strategy & Commit Policy

ModelMesh aims for a clean, authentic, portfolio-grade Git history that tells the story of how the system was engineered — **never** inflated or fabricated.

---

## 1. Branching Model

- `main` — always reflects verified, working progress at the end of completed logical tasks/phases.
- Feature branches (recommended from Phase 1 onward):
  - `feat/<phase-or-scope>` (e.g., `feat/phase-1-backend-skeleton`)
  - `fix/<short-description>`
  - `docs/<short-description>`
  - `refactor/<short-description>`
- Merge cleanly into `main` only after lint, type checks, and relevant tests pass.
- Do **not** rewrite or force-push published history without explicit approval.

---

## 2. Conventional Commits Format

```text
<type>(<scope>): <imperative summary>

[optional body explaining WHY, key trade-offs, or migration impact]

[optional footer: Refs, BREAKING CHANGE]
```

### Allowed Types
- `feat` — new capability or endpoint
- `fix` — bug fix (paired with a regression test)
- `refactor` — structural improvement with no behavior change
- `test` — adding or improving tests
- `docs` — documentation, ADRs, README, rules
- `chore` — tooling, configs, `.gitignore`, dependency maintenance
- `ci` — GitHub Actions workflows and automation
- `build` — Dockerfiles, packaging, build scripts
- `perf` — measured performance improvement

### Common Scopes
`repo`, `docs`, `adr`, `core`, `db`, `migrations`, `auth`, `orgs`, `api-keys`, `providers`, `gateway`, `routing`, `resilience`, `rate-limit`, `budgets`, `usage`, `audit`, `benchmarks`, `observability`, `frontend`, `infra`, `ci`, `security`

### Examples
- `docs(architecture): document modular monolith boundaries and request lifecycle`
- `feat(resilience): add jittered exponential backoff retry executor`
- `test(budgets): verify concurrent reservations enforce hard limit`
- `fix(ssrf): reject ipv6-mapped loopback addresses in provider url validator`

---

## 3. Atomicity & History Quality Rules

- **Do**:
  - Group one cohesive logical unit per commit (implementation + direct unit test, or schema + migration).
  - Keep every commit buildable and truthful.
  - Explain non-obvious rationale in commit bodies.
- **Do NOT**:
  - Manufacture commits or split trivial one-line edits to chase a number.
  - Commit empty files or placeholder modules.
  - Commit `.env`, credentials, build artifacts, or editor junk.
  - Bundle unrelated refactors with feature work.

---

## 4. Target Commit Budget (Organic)

Expected total: **~195–252 genuine commits** across Phases 0–12 (landing cleanly in the 170–235 target band, up to 250–300 if justified by real engineering work such as frontend modules, security tests, and observability polish).

| Phase | Planned Commit Range | Example Natural Units |
| --- | --- | --- |
| Phase 0 | 3–5 | Baseline configs, AGENTS/rules, core docs, roadmap/risks/ADRs |
| Phase 1 | 12–16 | Packaging, settings, exceptions, logging/redaction, middleware, health, Compose |
| Phase 2 | 15–20 | Engine/UoW, domain model groups, Alembic setup, migrations, seed CLI, DB tests |
| Phase 3 | 18–22 | Security crypto, auth, orgs/RBAC, API keys, rotation/revocation, audit, IDOR tests |
| Phase 4 | 18–22 | Base contract, SSRF guard, Mock/OpenAI/Gemini/Ollama adapters, contract suite |
| Phase 5 | 14–18 | Schemas, gateway orchestrator, attempt logging, `/v1` routes, E2E mock tests |
| Phase 6 | 18–22 | Routing strategies, retry/jitter, circuit breaker, fallback chain, fault tests |
| Phase 7 | 18–22 | Redis pool, Lua limiter, pricing/cost math, budget reserve/reconcile, concurrency |
| Phase 8 | 14–18 | OTel tracing, Prometheus metrics, alerts, Collector config, Grafana dashboard |
| Phase 9 | 14–18 | Suite/run models, eval runner, comparison aggregation, benchmark API & tests |
| Phase 10 | 25–32 | Frontend scaffold, API client/Zod, auth shell, one cohesive slice per admin feature |
| Phase 11 | 16–22 | Dockerfiles, full Compose, CI workflow, Docker workflow, security/smoke verification |
| Phase 12 | 10–15 | Anthropic adapter, streaming (if approved), final polish & walkthrough docs |

---

## 5. Pre-Commit Verification Checklist

1. `git status` and `git diff --staged` reviewed — zero secrets, debug prints, or stray files.
2. Relevant formatter, linter, type checker, and test suite executed.
3. Docs/ADRs updated if behavior, schema, API, or env vars changed.
4. Commit message accurately summarizes the actual diff.

---

## 6. Release Tagging

Use Semantic Versioning tags once major milestones are verified:
- `v0.1.0` — Core gateway working end to end (after Phase 5)
- `v0.5.0` — Routing, resilience, rate limiting, budgets & observability complete (after Phase 8)
- `v1.0.0` — Admin dashboard, benchmarks, CI/CD & Docker prod readiness (after Phase 11)
