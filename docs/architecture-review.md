# Final Architecture Review & Technical Debt

## 1. Strengths of the Current Architecture

- **Clean modular monolith boundaries**: Domain logic is cleanly isolated under `backend/src/modelmesh/modules/` (`auth`, `organizations`, `api_keys`, `catalog`, `routing`, `resilience`, `rate_limit`, `budgets`, `usage`, `audit`, `gateway`, `benchmarks`), while `providers/` has zero FastAPI or SQLAlchemy imports.
- **Zero vendor SDK lock-in**: Direct async `httpx.AsyncClient` adapters (`OpenAI`, `Gemini`, `Anthropic`, `Ollama`, `Mock`) let ModelMesh own timeouts, redirects, error normalization, SSE streaming (`OpenAI`, `Anthropic`, `Mock`), retries, circuit breaking, and fallback chains.
- **Financial correctness**: Integer `micro_usd` storage + `Decimal` (`ROUND_HALF_UP`) math avoids floating-point drift; two-phase reservation (`Tx A` → outbound call → `Tx B`) avoids holding DB locks across slow LLM calls and prevents concurrent overspend.
- **Defense-in-depth security**: Argon2id passwords, dummy timing shield, Redis login throttling & refresh-token JTI revocation, HMAC-SHA256 API keys with constant-time verify, per-key `allowed_models`, strict org-scoped RBAC/IDOR guards (`404`), SSRF validation, Gemini header auth, Anthropic `x-api-key` header auth, recursive log redaction, and production fail-fast settings validation.
- **Deterministic evaluation & observability**: OpenTelemetry spans share a single trace ID across DB/Redis/gateway/routing/attempts; bounded-cardinality Prometheus metrics feed provisioned Grafana dashboards; benchmarks use deterministic scoring (no blind LLM-as-judge claims) exposed via `/api/v1/orgs/{org_id}/benchmarks` and the React Benchmarks comparison page.
- **Multi-worker readiness**: Atomic Lua-backed `RedisCircuitBreakerStore`, `RedisModelHealthTracker`, `RedisIdempotencyStore`, and `RedisTokenBucketBackend` are implemented and unit-tested alongside in-memory adapters for zero-dependency test runs.

## 2. Known Technical Debt & Honest Limitations

| Priority | Item | Impact | Recommended Next Step |
| --- | --- | --- | --- |
| **High** | Live Docker/Postgres/Redis execution not run locally | Docker Desktop was stopped during development; migration online execution, live Redis Lua script execution, and Postgres `SELECT ... FOR UPDATE` row-locking must be verified in CI or on a Docker-enabled host. | Inspect GitHub Actions CI run on `main`; start Docker Desktop locally to run smoke tests and capture live screenshots. |
| **Medium** | Wire async Redis breaker/health stores into `GatewayService` | `RedisCircuitBreakerStore` and `RedisModelHealthTracker` are implemented & unit-tested; `GatewayService` and `RoutingEngine` still call the sync in-memory registries by default in `main.py`. | Add async protocol integration behind a feature flag (`DISTRIBUTED_RESILIENCE_BACKEND=redis`) when deploying >1 API worker. |
| **Medium** | Gemini & Ollama SSE streaming adapters | `Mock`, `OpenAI`, `Anthropic`, and `POST /v1/chat/completions` (`stream: true`) support SSE streaming; Gemini and Ollama streaming remain optional enhancements. | Add `stream_chat_completion` to `gemini.py` and `ollama.py` with MockTransport contract tests. |
| **Medium** | `recharts` v2 deprecation & npm audit advisories | `npm install` reported 4 advisories and deprecated `recharts@2.x`. | Upgrade to Recharts v3 and review `npm audit` findings before public prod deploy. |
| **Low** | Windows workspace path containing `&` | Breaks npm `.cmd` shim wrappers on Windows (invoking `node ./node_modules/...` works cleanly). | Rename local folder without `&` or run npm inside Linux/Docker/CI. |
