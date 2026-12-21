# API Design Specification (Planned)

ModelMesh exposes two logical API surfaces on the same FastAPI modular monolith:

1. **Gateway Data Plane (`/v1/*`)** — OpenAI-compatible unified LLM inference API authenticated with developer **API Keys**.
2. **Management Control Plane (`/api/v1/*`)** — REST API powering the React admin dashboard and automation, authenticated with user **JWTs** and org-scoped **RBAC**.
3. **Health & Observability** — `/health/live`, `/health/ready`, and `/metrics`.

> All endpoints below are **planned** (not yet implemented in Phase 0). Interactive OpenAPI docs will be generated automatically at `/docs` in development.

---

## 1. Authentication Schemes

| Surface | Header | Notes |
| --- | --- | --- |
| Gateway (`/v1/*`) | `Authorization: Bearer mm_live_<id>_<secret>` | Hashed via HMAC-SHA256; bound to a single organization and optional scopes |
| Management (`/api/v1/*`) | `Authorization: Bearer <jwt_access_token>` | Short-lived JWT (default 30 min) + refresh token rotation |
| Org Context (mgmt) | Path param `/orgs/{org_id}/...` | Verified against authenticated user's `org_memberships` on every call |

---

## 2. Standard Error Envelope

All errors return a consistent, secret-safe JSON structure:

```json
{
  "error": {
    "code": "rate_limit_exceeded",
    "message": "Rate limit exceeded for requests per minute.",
    "request_id": "req_01JXYZ...",
    "retry_after_seconds": 12,
    "details": {}
  }
}
```

- Never includes stack traces, SQL errors, internal hostnames, API key fragments, or raw upstream provider auth responses.
- Gateway routes may map error codes cleanly to standard HTTP statuses (`400`, `401`, `402`, `403`, `404`, `422`, `429`, `502`, `503`, `504`).

---

## 3. Response Headers

| Header | Purpose |
| --- | --- |
| `X-Request-Id` | Unique correlation ID (accepted from client if valid format, otherwise generated) |
| `X-ModelMesh-Provider` | Provider that fulfilled the request |
| `X-ModelMesh-Model` | Concrete model used |
| `X-ModelMesh-Fallback` | `true` if a fallback candidate was used |
| `X-ModelMesh-Attempts` | Total provider attempts performed |
| `X-RateLimit-Limit-RPM` / `X-RateLimit-Remaining-RPM` | Sliding-window RPM quota status |
| `Retry-After` | Seconds to wait on `429` or `503` responses |

---

## 4. Planned Endpoint Map

### Health & Telemetry
| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/health/live` | Public | Process liveness probe |
| `GET` | `/health/ready` | Public | Readiness probe (PostgreSQL + Redis ping) |
| `GET` | `/metrics` | Internal | Prometheus exposition endpoint |

### Gateway Data Plane (`/v1`)
| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `POST` | `/v1/chat/completions` | API Key | Unified chat completion with routing, retries, breaker, fallback, budget & rate limits |
| `GET` | `/v1/models` | API Key | List enabled models & routing aliases visible to the organization |

> **Streaming note**: Non-streaming JSON completions are delivered in Phase 5; SSE streaming (`stream: true`) is planned as an optional Phase 12 enhancement after core accounting and fallback semantics are battle-tested.

### Authentication & Profile (`/api/v1/auth`)
| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `POST` | `/api/v1/auth/register` | Public (configurable) | Register a user account |
| `POST` | `/api/v1/auth/login` | Public | Issue access + refresh tokens |
| `POST` | `/api/v1/auth/refresh` | Refresh Token | Rotate refresh token and issue new access token |
| `POST` | `/api/v1/auth/logout` | JWT | Invalidate session/refresh token |
| `GET` | `/api/v1/auth/me` | JWT | Current user profile & org memberships |

### Organizations & Members (`/api/v1/orgs`)
| Method | Path | Role | Description |
| --- | --- | --- | --- |
| `POST` | `/api/v1/orgs` | Authenticated | Create organization (caller becomes `owner`) |
| `GET` | `/api/v1/orgs` | Authenticated | List caller's organizations |
| `GET` | `/api/v1/orgs/{org_id}` | `viewer+` | Get org details |
| `PATCH` | `/api/v1/orgs/{org_id}` | `admin+` | Update org metadata |
| `GET` | `/api/v1/orgs/{org_id}/members` | `admin+` | List org members |
| `POST` | `/api/v1/orgs/{org_id}/members` | `admin+` | Add member with role |
| `PATCH` | `/api/v1/orgs/{org_id}/members/{user_id}` | `owner` | Change member role |
| `DELETE` | `/api/v1/orgs/{org_id}/members/{user_id}` | `owner` | Remove member |

### Developer API Keys (`/api/v1/orgs/{org_id}/api-keys`)
| Method | Path | Role | Description |
| --- | --- | --- | --- |
| `POST` | `/` | `developer+` | Create API key (returns plaintext secret **once**) |
| `GET` | `/` | `viewer+` | List keys (prefix, name, scopes, expiry, last_used; never hash/secret) |
| `PATCH` | `/{key_id}` | `developer+` | Update name/scopes/rate-limit overrides (admin+) |
| `POST` | `/{key_id}/rotate` | `developer+` | Issue replacement secret and revoke/grace-expire old key |
| `DELETE` | `/{key_id}` | `developer+` | Revoke API key immediately |

### Providers & Models (`/api/v1/providers`, `/api/v1/models`)
| Method | Path | Role | Description |
| --- | --- | --- | --- |
| `GET` | `/api/v1/providers` | Authenticated | List providers and live circuit-breaker health |
| `POST` | `/api/v1/providers` | Platform Admin | Register provider (SSRF-validated URL) |
| `PATCH` | `/api/v1/providers/{id}` | Platform Admin | Enable/disable or update non-secret config |
| `GET` | `/api/v1/models` | Authenticated | List models and pricing |
| `POST` | `/api/v1/models` | Platform Admin | Register model + pricing |
| `PATCH` | `/api/v1/models/{id}` | Platform Admin | Update pricing/status/capabilities |

### Routing Policies (`/api/v1/orgs/{org_id}/routing-policies`)
| Method | Path | Role | Description |
| --- | --- | --- | --- |
| `GET` | `/` | `viewer+` | List org & inherited default routing policies |
| `POST` | `/` | `admin+` | Create routing policy and ordered/weighted targets |
| `PATCH` | `/{policy_id}` | `admin+` | Update strategy, targets, retry/timeout settings |
| `DELETE` | `/{policy_id}` | `admin+` | Disable/delete org policy |

### Budgets & Usage (`/api/v1/orgs/{org_id}/budgets`, `/usage`)
| Method | Path | Role | Description |
| --- | --- | --- | --- |
| `GET` | `/budgets` | `viewer+` | List org & user budgets with spent/reserved totals |
| `POST` | `/budgets` | `admin+` | Create org or user budget |
| `PATCH` | `/budgets/{budget_id}` | `admin+` | Update limit, hard/soft flag, alert threshold |
| `GET` | `/usage/summary` | `viewer+` | Aggregated tokens, cost, latency, error rate by period/provider/model |
| `GET` | `/usage/timeseries` | `viewer+` | Time-bucketed metrics for dashboard charts |

### Request Logs & Audit (`/api/v1/orgs/{org_id}/logs`, `/audit-logs`)
| Method | Path | Role | Description |
| --- | --- | --- | --- |
| `GET` | `/logs/requests` | `developer+` | Paginated gateway request logs (filter by status, model, fallback, date) |
| `GET` | `/logs/requests/{request_id}` | `developer+` | Full request summary + ordered `provider_attempts` |
| `GET` | `/audit-logs` | `admin+` | Paginated management audit trail |

### Benchmarks (`/api/v1/orgs/{org_id}/benchmarks`)
| Method | Path | Role | Description |
| --- | --- | --- | --- |
| `GET` | `/suites` / `POST` `/suites` | `developer+` | Manage prompt evaluation suites |
| `POST` | `/runs` | `developer+` | Trigger benchmark run across selected models |
| `GET` | `/runs` / `GET` `/runs/{run_id}` | `viewer+` | Inspect run status and side-by-side comparison metrics |

---

## 5. Pagination & Filtering Conventions

- Management list endpoints use explicit bounded pagination: `limit` (default `50`, max `100`) and cursor or `offset` (cursor preferred for log tables).
- Date range filters (`from`, `to`) require ISO-8601 UTC timestamps and enforce a maximum query window (e.g., 90 days) to prevent unbounded table scans.
