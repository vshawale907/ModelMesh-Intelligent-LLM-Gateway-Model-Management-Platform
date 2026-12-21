# Final Architecture Review & Technical Debt

## 1. Strengths of the Current Architecture

- **Clean modular monolith boundaries**: Domain logic is cleanly isolated under `backend/src/modelmesh/modules/` (`auth`, `organizations`, `api_keys`, `catalog`, `routing`, `resilience`, `rate_limit`, `budgets`, `usage`, `audit`, `gateway`, `benchmarks`), while `providers/` has zero FastAPI or SQLAlchemy imports.
- **Zero vendor SDK lock-in**: Direct async `httpx.AsyncClient` adapters (`OpenAI`, `Gemini`, `Ollama`, `Mock`) let ModelMesh own timeouts, redirects, error normalization, retries, circuit breaking, and fallback chains.
- **Financial correctness**: Integer `micro_usd` storage + `Decimal` (`ROUND_HALF_UP`) math avoids floating-point drift; two-phase reservation (`Tx A` → outbound call → `Tx B`) avoids holding DB locks across slow LLM calls and prevents concurrent overspend.
- **Defense-in-depth security**: Argon2id passwords, dummy timing shield, Redis login throttling & refresh-token JTI revocation, HMAC-SHA256 API keys with constant-time verify, per-key `allowed_models`, strict org-scoped RBAC/IDOR guards (`404`), SSRF validation, Gemini header auth, recursive log redaction, and production fail-fast settings validation.
- **Deterministic evaluation & observability**: OpenTelemetry spans share a single trace ID across DB/Redis/gateway/routing/attempts; bounded-cardinality Prometheus metrics feed provisioned Grafana dashboards; benchmarks use deterministic scoring (no blind LLM-as-judge claims).

## 2. Known Technical Debt & Honest Limitations

| Priority | Item | Impact | Recommended Next Step |
| --- | --- | --- | --- |
| **High** | Live Docker/Postgres/Redis execution not run locally | Docker Desktop was stopped during development; migration online execution, live Redis Lua script execution, and Postgres `SELECT ... FOR UPDATE` row-locking must be verified in CI or on a Docker-enabled host. | Push and inspect first GitHub Actions CI run; start Docker Desktop locally to run smoke tests. |
| **High** | Public `/v1/chat/completions` & `/v1/models` API-key inference routes | Playground route (`/api/v1/orgs/{org_id}/playground/chat`) exercises the full gateway stack under JWT auth, while external SDK-compatible `/v1/chat/completions` authenticated with Bearer `mm_live_*` API keys should be wired next. | Add `api/v1/chat.py` reusing the exact shared gateway execution service + `RateLimiterService`. |
| **Medium** | `CircuitBreakerRegistry` & `ModelHealthTracker` are in-memory | Multi-worker deployments maintain per-process breaker/EWMA state (split-brain under horizontal scale). | Implement a Redis-backed `CircuitBreakerStore` adapter when running >1 API worker. |
| **Medium** | Persistent `idempotency_key` store | Parameter exists on `GatewayService.execute_with_policy()`, but Redis deduplication backing store is not wired yet. | Store `(org_id, idempotency_key)` response cache in Redis with short TTL. |
| **Medium** | `benchmarks` HTTP API & UI page | Models, migration `0006`, deterministic evaluators, and `BenchmarkRunner` exist and are unit-tested, but REST endpoints & a dedicated React Benchmarks page are not wired yet. | Add `/api/v1/orgs/{org_id}/benchmarks` and a Recharts comparison page. |
| **Medium** | `recharts` v2 deprecation & npm audit advisories | `npm install` reported 4 advisories and deprecated `recharts@2.x`. | Upgrade to Recharts v3 and review `npm audit` findings before public prod deploy. |
| **Low** | SSE streaming & Anthropic adapter | Non-streaming JSON completions across OpenAI, Gemini, Ollama, and Mock are implemented; streaming & Anthropic remain optional post-v1.0 enhancements. | Add after `/v1/chat/completions` API-key route is live. |
| **Low** | Windows workspace path containing `&` | Breaks npm `.cmd` shim wrappers on Windows (invoking `node ./node_modules/...` works cleanly). | Rename local folder without `&` or run npm inside Linux/Docker/CI. |
