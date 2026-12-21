# Database Design & ER Diagram

PostgreSQL (accessed asynchronously via SQLAlchemy 2.x + `asyncpg`) is the system of record for tenancy, API keys, model catalog, routing policies, budgets, usage ledger, audit logs, and benchmarks. All schema changes are managed strictly through **Alembic** migrations.

---

## 1. Entity-Relationship Diagram

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ ORG_MEMBERSHIPS : has
    USERS ||--o{ ORG_MEMBERSHIPS : joins
    ORGANIZATIONS ||--o{ API_KEYS : owns
    USERS ||--o{ API_KEYS : creates
    ORGANIZATIONS ||--o{ ROUTING_POLICIES : defines
    ORGANIZATIONS ||--o{ BUDGETS : enforces
    USERS ||--o{ BUDGETS : scoped_to
    ORGANIZATIONS ||--o{ GATEWAY_REQUESTS : generates
    API_KEYS ||--o{ GATEWAY_REQUESTS : authenticates
    ROUTING_POLICIES ||--o{ GATEWAY_REQUESTS : guides
    GATEWAY_REQUESTS ||--o{ PROVIDER_ATTEMPTS : records
    GATEWAY_REQUESTS ||--o| USAGE_LEDGER : accounts
    PROVIDERS ||--o{ MODELS : offers
    MODELS ||--o{ ROUTING_POLICY_TARGETS : referenced_by
    ROUTING_POLICIES ||--o{ ROUTING_POLICY_TARGETS : contains
    MODELS ||--o{ PROVIDER_ATTEMPTS : serves
    ORGANIZATIONS ||--o{ BENCHMARK_SUITES : owns
    BENCHMARK_SUITES ||--o{ BENCHMARK_RUNS : executes
    BENCHMARK_RUNS ||--o{ BENCHMARK_RESULTS : produces
    MODELS ||--o{ BENCHMARK_RESULTS : evaluated_on
    ORGANIZATIONS ||--o{ AUDIT_LOGS : logs

    ORGANIZATIONS {
        uuid id PK
        string name
        string slug UK
        string status "active | suspended"
        timestamptz created_at
        timestamptz updated_at
    }

    USERS {
        uuid id PK
        string email UK
        string full_name
        string password_hash "Argon2id"
        boolean is_active
        boolean is_platform_admin
        timestamptz created_at
        timestamptz updated_at
    }

    ORG_MEMBERSHIPS {
        uuid id PK
        uuid organization_id FK
        uuid user_id FK
        string role "owner | admin | developer | viewer"
        timestamptz created_at
    }

    API_KEYS {
        uuid id PK
        uuid organization_id FK
        uuid created_by_user_id FK
        string name
        string key_prefix UK "e.g. mm_live_ab12cd34"
        string key_hash "HMAC-SHA256 hex digest"
        jsonb scopes
        int rate_limit_rpm_override "nullable"
        int rate_limit_tpm_override "nullable"
        timestamptz expires_at "nullable"
        timestamptz last_used_at "nullable"
        timestamptz revoked_at "nullable"
        timestamptz created_at
    }

    PROVIDERS {
        uuid id PK
        string slug UK "openai | gemini | ollama | mock | anthropic"
        string display_name
        string base_url "SSRF validated"
        boolean is_enabled
        boolean is_local
        jsonb config_json "non-secret config only"
        timestamptz created_at
        timestamptz updated_at
    }

    MODELS {
        uuid id PK
        uuid provider_id FK
        string model_key "provider-native model name"
        string display_name
        int context_window
        bigint input_cost_micro_usd_per_1k
        bigint output_cost_micro_usd_per_1k
        jsonb capabilities "chat, json_mode, tools, streaming"
        boolean is_enabled
        timestamptz created_at
        timestamptz updated_at
    }

    ROUTING_POLICIES {
        uuid id PK
        uuid organization_id FK "nullable for global defaults"
        string alias "e.g. default, fast, smart"
        string strategy "priority | weighted | cost_optimized | latency_aware"
        int max_retries
        int timeout_ms
        boolean is_default
        boolean is_enabled
        timestamptz created_at
        timestamptz updated_at
    }

    ROUTING_POLICY_TARGETS {
        uuid id PK
        uuid policy_id FK
        uuid model_id FK
        int priority_order
        int weight
        boolean is_enabled
    }

    BUDGETS {
        uuid id PK
        uuid organization_id FK
        uuid user_id FK "nullable for org-level budget"
        string period "daily | monthly"
        bigint limit_micro_usd
        bigint spent_micro_usd
        bigint reserved_micro_usd
        timestamptz period_start
        timestamptz period_end
        boolean hard_limit
        int alert_threshold_pct
        timestamptz updated_at
    }

    GATEWAY_REQUESTS {
        uuid id PK
        string request_id UK
        uuid organization_id FK
        uuid user_id FK "nullable"
        uuid api_key_id FK
        uuid routing_policy_id FK "nullable"
        string requested_model
        string final_provider
        string final_model
        string status "succeeded | failed | rejected"
        int http_status
        boolean fallback_used
        int attempt_count
        int latency_ms
        int prompt_tokens
        int completion_tokens
        bigint cost_micro_usd
        string error_code "nullable"
        jsonb metadata_redacted
        timestamptz created_at
    }

    PROVIDER_ATTEMPTS {
        uuid id PK
        uuid gateway_request_id FK
        uuid model_id FK "nullable"
        int attempt_number
        string provider_slug
        string model_key
        string outcome "success | retryable_error | fatal_error | timeout | breaker_open"
        int http_status "nullable"
        int latency_ms
        string error_class "nullable"
        string error_message_safe "nullable"
        boolean is_retry
        boolean is_fallback
        timestamptz created_at
    }

    USAGE_LEDGER {
        uuid id PK
        uuid gateway_request_id FK
        uuid organization_id FK
        uuid user_id FK "nullable"
        uuid api_key_id FK
        uuid model_id FK
        int prompt_tokens
        int completion_tokens
        int total_tokens
        bigint cost_micro_usd
        timestamptz recorded_at
    }

    BUDGET_RESERVATIONS {
        uuid id PK
        uuid budget_id FK
        string request_id
        bigint reserved_micro_usd
        bigint actual_micro_usd "nullable"
        string status "reserved | settled | released | expired"
        timestamptz expires_at
        timestamptz created_at
    }

    BENCHMARK_SUITES {
        uuid id PK
        uuid organization_id FK
        string name
        string description
        jsonb prompts_json
        timestamptz created_at
    }

    BENCHMARK_RUNS {
        uuid id PK
        uuid suite_id FK
        uuid created_by_user_id FK
        string status "pending | running | completed | failed"
        jsonb model_ids
        timestamptz started_at "nullable"
        timestamptz completed_at "nullable"
        timestamptz created_at
    }

    BENCHMARK_RESULTS {
        uuid id PK
        uuid run_id FK
        uuid model_id FK
        int prompt_index
        string status "succeeded | failed"
        int latency_ms
        int prompt_tokens
        int completion_tokens
        bigint cost_micro_usd
        string error_code "nullable"
        jsonb metrics_json
        timestamptz created_at
    }

    AUDIT_LOGS {
        uuid id PK
        uuid organization_id FK "nullable"
        uuid actor_user_id FK "nullable"
        string action "api_key.created, budget.updated, etc."
        string resource_type
        string resource_id
        string ip_address "nullable"
        jsonb diff_redacted
        timestamptz created_at
    }
```

---

## 2. Data Modeling & Precision Decisions

- **Monetary precision (`*_micro_usd` as `BIGINT`)**: Storing 1 USD = `1,000,000` micro-USD avoids floating-point rounding drift completely and supports sub-cent per-token pricing cleanly (`$0.00015 / 1k tokens = 150 micro-USD / 1k tokens`). Domain calculations convert to `Decimal` and round with `ROUND_HALF_UP`.
- **No provider secrets in PostgreSQL initially**: Provider API keys are loaded strictly from server-side environment variables / secret managers. (If encrypted per-org BYOK credentials are ever added post-MVP, they will require envelope encryption via KMS and a dedicated ADR.)
- **Prompt/response privacy**: `GATEWAY_REQUESTS` stores **redacted metadata only** by default (token counts, model, latency, error class, finish reason). Optional encrypted/opt-in prompt logging is disabled by default.
- **UUID primary keys**: UUIDv4 (or UUIDv7 when natively convenient) prevents sequential ID enumeration across tenants.

---

## 3. Critical Constraints & Indexes

| Table | Constraint / Index | Purpose |
| --- | --- | --- |
| `org_memberships` | `UNIQUE(organization_id, user_id)` | Prevent duplicate memberships |
| `api_keys` | `UNIQUE(key_prefix)` | O(1) lookup before constant-time HMAC check |
| `models` | `UNIQUE(provider_id, model_key)` | Prevent duplicate model registrations |
| `routing_policies` | Partial unique index on `(organization_id, alias)` where `is_enabled` | Deterministic policy resolution |
| `budgets` | `CHECK (limit_micro_usd >= 0 AND spent_micro_usd >= 0 AND reserved_micro_usd >= 0)` | Prevent negative corrupt balances |
| `gateway_requests` | `INDEX(organization_id, created_at DESC)` | Fast tenant log exploration |
| `provider_attempts` | `INDEX(gateway_request_id, attempt_number)` | Ordered attempt drill-down |
| `usage_ledger` | `INDEX(organization_id, recorded_at DESC)` | Fast cost/token rollups |
| `budget_reservations` | `INDEX(status, expires_at)` | Reap stale reservations safely |
| `audit_logs` | `INDEX(organization_id, created_at DESC)` | Compliance/admin audit timeline |

---

## 4. Concurrency & Transaction Rules

- **Budget reservation (`Tx A`)**: Uses conditional atomic update:
  ```sql
  UPDATE budgets
  SET reserved_micro_usd = reserved_micro_usd + :estimate
  WHERE id = :budget_id
    AND (hard_limit = false OR spent_micro_usd + reserved_micro_usd + :estimate <= limit_micro_usd)
  RETURNING id;
  ```
  (Or `SELECT ... FOR UPDATE` when reserving across both org and user budgets in deterministic lock order: org first, then user, to avoid deadlocks.)
- **Budget settlement (`Tx B`)**: Marks reservation `settled`, decrements `reserved_micro_usd` by the original estimate, increments `spent_micro_usd` by actual cost, and inserts `usage_ledger`, `gateway_requests`, and `provider_attempts` in one atomic commit.
- **On unrecoverable failure / crash**: Stale `budget_reservations` past `expires_at` are released by a periodic cleanup job (idempotent via `status = 'reserved'` check).
- **Migrations**: Alembic scripts must be reversible (`upgrade` and `downgrade`), reviewed for locks on existing tables, and tested from a clean database in CI.
