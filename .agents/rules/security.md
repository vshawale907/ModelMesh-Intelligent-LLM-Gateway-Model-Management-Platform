# Security Rules (OWASP API Security Top 10 Baseline)

## Secrets & Credentials

1. **Zero hardcoded secrets**: Never embed API keys, JWT secrets, HMAC peppers, passwords, or private keys in source code, tests, fixtures, Dockerfiles, or docs.
2. **Environment hygiene**: Never commit `.env` or `.env.*` (only `.env.example` with placeholders). Never place server-side secrets in `VITE_*` frontend variables.
3. **Fail fast on weak config**: In non-development environments, startup validation must reject missing/default/short `JWT_SECRET_KEY` and `API_KEY_HMAC_SECRET`.
4. **Log redaction**: Never log `Authorization`, `X-API-Key`, `Cookie`, provider keys, JWTs, or database URLs with credentials. Prompt/completion bodies must be omitted unless explicitly enabled (`LOG_PROMPT_CONTENT` / `LOG_RESPONSE_CONTENT`).

## Authentication & API Keys

- Hash user passwords with **Argon2id** (via a vetted library such as `argon2-cffi`).
- Developer API keys use a recognizable prefix + random entropy (e.g. `mm_live_<key_id>_<secret>`), stored only as a lookup prefix + **HMAC-SHA256** digest keyed by `API_KEY_HMAC_SECRET`.
- Compare digests in constant time (`hmac.compare_digest`).
- Return plaintext API key material **once** at creation; never re-display or log it.
- Support expiration and immediate revocation (and invalidate any short-TTL auth cache).

## Authorization & Tenant Isolation (BOLA / IDOR)

- Every tenant-scoped DB query must include `organization_id` derived from the **verified auth context** (JWT membership check or API key org binding), never blindly trusted from a client request body.
- Validate role permissions (`owner`, `admin`, `developer`, `viewer`) on every management route via explicit dependencies.
- Return `404` or `403` consistently without leaking cross-tenant resource existence.

## Input Validation, Injection & SSRF

- Validate all request payloads, query params, and pagination bounds with Pydantic v2 (strict limits on message count, `max_tokens`, string lengths, and body size).
- Use SQLAlchemy parameterized queries exclusively; never interpolate user input into raw SQL or `text()`.
- Validate custom/self-hosted provider base URLs against an SSRF policy:
  - Allow only `http`/`https` schemes.
  - Block link-local/metadata endpoints (`169.254.169.254`, `fd00::/8`, etc.).
  - Resolve DNS and verify target IPs against blocked CIDR ranges unless explicitly allowlisted via `PROVIDER_ALLOWED_HOSTS` / `ALLOW_PRIVATE_PROVIDER_HOSTS`.
  - Disable automatic HTTP redirects or re-validate redirect targets before following.
- Enforce safe error responses: never expose stack traces, SQL errors, internal hostnames, or raw upstream provider auth errors to API clients.
- Use explicit CORS origins (never `*` with credentials) and add baseline security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, etc.).
