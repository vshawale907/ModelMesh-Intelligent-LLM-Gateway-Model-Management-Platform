# ADR-0003: Developer API Key Format, HMAC Hashing & Dual Auth Model

- **Status**: Accepted
- **Date**: 2026-12-21

## Context

ModelMesh serves two distinct caller types:
- **Machine clients / applications** sending high-frequency inference requests to `/v1/*`.
- **Human operators / developers** managing organizations, routing policies, budgets, and logs in the React admin dashboard via `/api/v1/*`.

Developer API keys are high-value bearer secrets and must never be stored in plaintext or exposed again after creation.

## Decision

1. Use **two distinct auth mechanisms**:
   - Control plane (`/api/v1/*`): User accounts (Argon2id passwords) with short-lived JWT access tokens and rotatable refresh tokens + org-scoped RBAC.
   - Data plane (`/v1/*`): Developer API keys scoped to an organization.
2. Format developer API keys as `<prefix>_<8-char-id>_<32-byte-csprng-secret>` (e.g., `mm_live_ab12cd34_...`).
3. Store only the **lookup prefix** (`key_prefix`, unique index) and **`HMAC-SHA256(API_KEY_HMAC_SECRET, full_key)`** hex digest. Verify using `hmac.compare_digest`.
4. Return the plaintext key **once** upon creation/rotation.

## Alternatives Considered

- **Plain SHA-256 without HMAC pepper**: Stronger keys resist brute force, but HMAC-SHA256 with a separate environment-stored secret adds defense-in-depth if the database is leaked alone.
- **Argon2id for every API key request**: Secure, but intentionally CPU/memory-heavy (~tens of milliseconds per request), which degrades gateway latency under high throughput for already high-entropy (256-bit) random keys. Argon2id is used for low-entropy human passwords instead.
- **Single JWT for both humans and service traffic**: Poor developer UX for long-lived service integrations and lacks clean per-app key revocation/rotation.

## Consequences

- **Positive**: Sub-millisecond key verification, instant revocation, secret-safe DB dumps, clear visual key prefix for humans & secret scanners.
- **Trade-off**: Rotating `API_KEY_HMAC_SECRET` requires dual-secret verification or re-issuing keys (documented for future key-versioning if needed).
