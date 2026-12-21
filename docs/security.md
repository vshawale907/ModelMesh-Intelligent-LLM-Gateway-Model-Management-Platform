# Security Architecture & Threat Model

ModelMesh handles multi-tenant API credentials, upstream LLM provider secrets, spending budgets, and potentially sensitive prompts. Security controls follow the **OWASP API Security Top 10 (2023)** baseline.

---

## 1. Key Assets & Trust Boundaries

1. **Upstream Provider Credentials** (`OPENAI_API_KEY`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`) — highest sensitivity; server-side only.
2. **Developer API Keys** (`mm_live_*`) — bearer credentials granting spend against an organization's budgets.
3. **JWT Signing & API Key HMAC Secrets** — cryptographic roots of trust.
4. **Tenant Data & Usage/Cost Records** — strictly isolated per organization.
5. **User Prompts & Model Outputs** — treated as sensitive; redacted from logs by default.
6. **External/Self-Hosted Provider URLs** — untrusted input surface (SSRF risk if configurable).

---

## 2. OWASP API Security Top 10 Mapping

| Risk | ModelMesh Control | Verification |
| --- | --- | --- |
| **API1: Broken Object Level Authorization (BOLA/IDOR)** | Every tenant query scopes by verified `organization_id` from JWT membership or API key binding. UUID primary keys used throughout. | Security integration tests attempting cross-org read/update/delete |
| **API2: Broken Authentication** | Argon2id password hashes; short-lived JWTs; HMAC-SHA256 hashed API keys with constant-time compare (`hmac.compare_digest`); instant revocation; login throttling. | Auth unit + negative API tests (expired, revoked, tampered, wrong prefix) |
| **API3: Broken Object Property Level Authorization** | Explicit Pydantic v2 request/response DTOs (never bind ORM models directly). Separate admin vs user fields (`is_platform_admin`, `role`, `spent_micro_usd` read-only). | Schema & mass-assignment tests |
| **API4: Unrestricted Resource Consumption** | Redis atomic RPM/TPM rate limiting, `MAX_REQUEST_BODY_BYTES`, Pydantic bounds on message count & `max_tokens`, HTTPX timeouts, global gateway deadline, bounded pagination. | Rate-limit, payload-size, and timeout tests |
| **API5: Broken Function Level Authorization** | Explicit RBAC dependencies (`owner`, `admin`, `developer`, `viewer`, `platform_admin`) on every control-plane route. | Role matrix tests for every management endpoint |
| **API6: Unrestricted Access to Sensitive Business Flows** | Pre-flight atomic budget reservations + hard limits prevent unbounded LLM spend; concurrency-safe reservation locking. | Parallel budget exhaustion / race-condition tests |
| **API7: Server-Side Request Forgery (SSRF)** | `core/ssrf.py` restricts schemes (`http`/`https`), blocks link-local/metadata IPs (`169.254.169.254`, `100.64.0.0/10`, IPv6 equivalents), validates DNS-resolved IPs, honors explicit `PROVIDER_ALLOWED_HOSTS` allowlist, disables unsafe redirects. | SSRF unit tests covering private IPs, metadata IPs, IPv6-mapped IPv4, redirects |
| **API8: Security Misconfiguration** | Strict Pydantic settings validation (reject weak/default secrets outside `development`), explicit CORS origins, security response headers, non-root Docker containers, no debug traces in prod. | Config startup failure tests + header assertions |
| **API9: Improper Inventory Management** | Versioned routes (`/v1`, `/api/v1`), single OpenAPI source of truth, deprecated fields removed deliberately. | Route inventory review in CI |
| **API10: Unsafe Consumption of APIs** | Strict schema validation of upstream provider responses, size caps, timeout enforcement, safe error normalization without forwarding raw upstream headers/credentials. | Provider contract tests with malformed/oversized/error upstream responses |

---

## 3. Secret & API Key Lifecycle

- **Generation**: `mm_live_<8-char-base62-id>_<32-byte-csprng-secret>` generated via Python `secrets`.
- **Storage**: Only `key_prefix` (for lookup) and `HMAC-SHA256(API_KEY_HMAC_SECRET, full_key)` are stored in PostgreSQL. See [ADR-0003](adr/0003-api-key-hashing-and-auth.md).
- **Display**: Plaintext key returned strictly once in the `201 Created` creation/rotation response. Subsequent `GET` requests show only metadata and masked prefix (`mm_live_ab12****`).
- **Revocation**: Sets `revoked_at = now()`, immediately blocking future requests and purging any short-lived Redis auth cache entry.
- **Rotation**: Supports issuing a replacement key and revoking the old key (or assigning a brief expiry window for zero-downtime rollover).

---

## 4. Logging & Privacy Hygiene

- Redact headers: `authorization`, `x-api-key`, `cookie`, `set-cookie`, `proxy-authorization`.
- Redact keys matching patterns: `api_key`, `secret`, `password`, `token`, `dsn` (when URL contains credentials).
- `LOG_PROMPT_CONTENT=false` and `LOG_RESPONSE_CONTENT=false` by default; even if enabled in local dev, enforce truncation limits.
- Never embed secrets in OpenTelemetry span attributes or Prometheus labels.

---

## 5. Production Deployment Hardening Checklist (Phase 11)

- [ ] TLS termination at reverse proxy / ingress.
- [ ] Non-root user in backend and frontend Docker images.
- [ ] Separate/internal network restriction on `/metrics`, PostgreSQL, Redis, Prometheus, Grafana.
- [ ] Secrets injected from container orchestrator / vault (never baked into image layers).
- [ ] Dependency vulnerability scanning (`pip-audit`, `npm audit`) and static analysis in CI.
- [ ] Database backups and point-in-time recovery strategy documented.
