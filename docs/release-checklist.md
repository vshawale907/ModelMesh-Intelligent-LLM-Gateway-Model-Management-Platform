# Public Release Checklist (v1.0.0-rc)

Honest status of every release gate — **do not claim production readiness for unchecked items.**

## Code & Automated Tests
- [x] Backend Ruff formatting (`ruff format --check`) passes
- [x] Backend Ruff linting (`ruff check`) passes
- [x] Backend strict MyPy (`mypy src tests`) passes
- [x] Backend unit, contract, API, auth/OWASP security, concurrency, routing, telemetry & benchmark tests pass
- [x] Alembic migrations `0001` through `0006` generate clean PostgreSQL DDL offline
- [x] Frontend strict TypeScript (`tsc --noEmit`), route-level code splitting, Vitest flows/component tests, and Vite production build pass
- [x] Public OpenAI-compatible `/v1/models` and `/v1/chat/completions` (JSON + SSE streaming + `Idempotency-Key`) implemented and API-tested
- [x] Anthropic Messages API adapter (JSON + SSE streaming) implemented and contract-tested
- [x] Organization-scoped Benchmarks REST API and React comparison page implemented and tested
- [x] Atomic Redis Lua `RedisCircuitBreakerStore` and `RedisModelHealthTracker` implemented and unit-tested *(not yet wired as default in `GatewayService`)*
- [ ] Live PostgreSQL 16 + Redis 7 integration tests & `upgrade -> downgrade -> upgrade` executed *(blocked locally because Docker Desktop daemon is stopped; configured to run automatically in GitHub Actions CI)*
- [ ] Live cloud calls against real OpenAI / Gemini / Anthropic / Ollama endpoints verified with real credentials

## Security & Privacy
- [x] Zero hardcoded API keys, JWT secrets, or DB passwords in repo (regex scan run)
- [x] `.env` excluded in `.gitignore`; `.env.example` contains placeholders only
- [x] Developer API keys hashed with HMAC-SHA256 + unique prefix + constant-time verify
- [x] Plaintext API keys displayed strictly once at creation/rotation
- [x] Per-key `allowed_models` permissions enforced
- [x] Cross-org BOLA/IDOR returns `404` without leaking tenant existence
- [x] SSRF validator blocks metadata/link-local/private IPs and disables unsafe redirects
- [x] Gemini API key passed via `x-goog-api-key` header (never query string); Anthropic key passed via `x-api-key` header
- [x] `LOG_PROMPT_CONTENT=false` and `LOG_RESPONSE_CONTENT=false` enforced in production config validation
- [x] Non-root multi-stage Dockerfiles (`backend/Dockerfile`, `frontend/Dockerfile`) with `no-new-privileges` & `read_only` root FS in `docker-compose.prod.yml`
- [ ] External penetration test & TLS ingress verification (deployment environment responsibility)
- [ ] Upgrade `recharts` from v2 to v3 and resolve `npm audit` advisories before public production deployment

## CI/CD & Documentation
- [x] GitHub Actions CI workflow (`.github/workflows/ci.yml`) — backend, frontend, migrations, secret scan
- [x] GitHub Actions Docker build workflow (`.github/workflows/docker.yml`)
- [x] Complete `README.md`, `docs/architecture.md`, `docs/database.md`, `docs/security.md`, `docs/routing-and-reliability.md`, `docs/observability-and-evaluation.md`, `docs/deployment.md`, `docs/architecture-review.md`, ADRs `0001`–`0004`
- [ ] Actual UI screenshots captured from a running Docker Compose stack (placeholder note documented honestly in `README.md`)
