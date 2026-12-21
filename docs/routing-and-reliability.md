# Routing & Provider Reliability Architecture

> **Honest scope statement**: ModelMesh currently implements **deterministic, rule- and policy-driven routing** using static metadata, tenant constraints, `Decimal` cost estimates, EWMA latency observations, and circuit-breaker health state. It does **not** claim dynamic AI/ML-based routing.

---

## 1. Routing Pipeline (`modules/routing/`)

Every policy-routed request passes through two deterministic stages in `RoutingEngine.select_candidates()`:

### Stage A — Hard Eligibility Filters
Candidates failing any gate are excluded and recorded in `RoutingDecision.filtered_out` for auditability:

| Gate | Rejection Reason |
| --- | --- |
| Enabled flag | `model_disabled` |
| Adapter registered | `provider_unavailable` |
| Organization provider allowlist | `org_provider_denied` |
| Model org allowlist | `org_model_denied` |
| Required capabilities (`json_mode`, `tools`, etc.) | `missing_capability` |
| Prompt tokens vs `context_window` | `context_window_exceeded` |
| Policy cost ceiling | `exceeds_policy_cost_cap` |
| Remaining org/user budget (`Decimal` lower-bound) | `insufficient_budget` |
| Circuit breaker state == `OPEN` | `circuit_breaker_open` |

### Stage B — Strategy Ordering

| Strategy | Ordering Rule |
| --- | --- |
| `explicit` | Matches `explicit_provider` / `explicit_model`, then appends eligible `fallback_chain` entries |
| `task_based` | Prefers candidates tagged for `task_type` (`coding`, `reasoning`, etc.), tie-broken by `priority` |
| `cost_aware` | Lowest blended `Decimal(input + output)` micro-USD per 1k tokens, tie-broken by `priority` |
| `latency_aware` | Lowest observed EWMA latency (ms), placing unmeasured models after measured ones |
| `health_aware` | Lowest observed failure rate, tie-broken by `priority` and cost |
| `auto` | Balanced policy: healthy (not ≥50% failure rate with ≥2 samples) → task match → priority → blended cost |

Any configured `fallback_chain` (e.g., `OpenAI → Gemini → Ollama`) is appended after deduplication, strictly keeping only candidates that passed all Stage A gates.

---

## 2. Retry, Backoff & Jitter (`modules/resilience/retry.py`)

- **Bounded retries**: Controlled per policy (`retry_max_attempts`, default `2`, capped at `5`) and bounded by the overall `request_deadline_seconds`.
- **Error classification**:
  - **Retryable**: `429` (`ProviderRateLimitError`), `5xx` / transient connect errors (`ProviderUnavailableError`), timeouts (`ProviderTimeoutError`).
  - **Non-retryable (NEVER retried)**: `401`/`403` (`ProviderAuthenticationError`), `400`/`404`/`422` (`ProviderBadRequestError`), missing credentials (`ProviderConfigurationError`), malformed responses (`ProviderResponseError`).
- **Full-jitter exponential backoff**:
  ```text
  exp_cap = min(max_delay_seconds, base_delay_seconds * 2^retry_index)
  delay   = uniform(0, exp_cap)
  ```
- **`Retry-After` handling**: Numeric `Retry-After` headers override jitter backoff up to `max_retry_after_seconds` and never exceed `remaining_deadline_seconds`.

---

## 3. Circuit Breaker State Machine (`modules/resilience/circuit_breaker.py`)

Scoped per `(provider, model)` with an injectable monotonic clock:

```mermaid
stateDiagram-v2
    [*] --> CLOSED
    CLOSED --> OPEN : consecutive retryable failures >= threshold
    OPEN --> HALF_OPEN : cooldown elapsed
    HALF_OPEN --> CLOSED : probe call(s) succeed
    HALF_OPEN --> OPEN : probe call fails (retryable)
```

- Permanent client/validation errors (`retryable=False`) **do not** trip the breaker.
- In `HALF_OPEN`, concurrent probes are capped by `half_open_max_calls` to prevent thundering-herd recovery storms.
- Circuit breaker state is currently in-memory per process; multi-worker Redis sharing is planned for Phase 8/scaling.

---

## 4. Attempt Tracking & Metrics (`modules/resilience/metrics.py`)

Every incoming policy-routed request receives **one logical `request_id`** and emits independent `AttemptRecord` entries (`attempt_number`, `provider`, `model`, `outcome`, `latency_ms`, `is_retry`, `is_fallback`, `http_status`, `failure_category`, `error_message_safe`).

`RoutingMetricsRecorder` tracks:
- `total_requests`, `succeeded_requests`, `failed_requests`
- `total_attempts`, `total_fallbacks`, `total_latency_ms`
- Breakdowns by `provider`, `model`, and `failure_category`

---

## 5. Verification Status (Honest Scope)

- **Deterministic fallback verified** in automated tests (`backend/tests/integration/test_routing_fallback.py`) using `MockProvider` as failing primary falling back to `OpenAIProvider`, `GeminiProvider`, and `OllamaProvider` adapters via `httpx.MockTransport`.
- **Live external cloud calls** (hitting OpenAI/Gemini servers or a running local Ollama daemon) require real credentials / running Ollama service and have **not** been executed in this automated test suite.
