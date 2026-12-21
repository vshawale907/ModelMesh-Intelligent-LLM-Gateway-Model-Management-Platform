# Public Release Checklist (v1.0.0-rc)

Honest status of every release gate — **do not claim production readiness for unchecked items.**

## Code & Automated Tests
- [x] Backend Ruff formatting (`ruff format --check`) passes
- [x] Backend Ruff linting (`ruff check`) passes
- [x] Backend strict MyPy (`mypy src tests`) passes
- [x] Backend unit, contract, API, auth/OWASP security, concurrency, routing, telemetry & benchmark tests pass
- [x] Alembic migrations `0001` through `0006` generate clean PostgreSQL DDL offline
- [x] Frontend strict TypeScript (`tsc --noEmit`), route-level code splitting, Vitest v5 flows/component tests, and Vite production build pass
- [x] Public OpenAI-compatible `/v1/models` and `/v1/chat/completions` (JSON + SSE streaming + `Idempotency-Key`) implemented and API-tested
- [x] All 5 provider adapters (**OpenAI**, **Anthropic**, **Gemini**, **Ollama**, **Mock**) support streaming and are contract-tested
- [x] Organization-scoped Benchmarks REST API and React comparison page implemented and tested
- [x] `ResilienceCoordinator` wired into `GatewayService` & app lifespan (`DISTRIBUTED_RESILIENCE_BACKEND=memory|redis`) with atomic Redis Lua `RedisCircuitBreakerStore` and `RedisModelHealthTracker`
- [x] Live PostgreSQL 16 + Redis 7 integration tests, `alembic upgrade -> downgrade -> upgrade`, and idempotent catalog seed **passed in GitHub Actions CI** (run `50755238079`)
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
- [x] Upgraded `recharts` to v3, `zod` to v4, and `vitest` to v5 (`npm audit`: **0 vulnerabilities**)

## CI/CD & Documentation
- [x] GitHub Actions CI workflow (`.github/workflows/ci.yml`) — backend, frontend, migrations, secret scan
- [x] GitHub Actions Docker build workflow (`.github/workflows/docker.yml`)
- [x] Complete `README.md`, `docs/architecture.md`, `docs/database.md`, `docs/security.md`, `docs/routing-and-reliability.md`, `docs/observability-and-evaluation.md`, `docs/deployment.md`, `docs/architecture-review.md`, ADRs `0001`–`0004`
- [ ] Actual UI screenshots captured from a running Docker Compose stack (placeholder note documented honestly in `README.md`)
