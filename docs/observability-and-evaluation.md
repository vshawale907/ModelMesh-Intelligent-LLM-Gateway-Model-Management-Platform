# Observability & Deterministic Model Evaluation

## 1. OpenTelemetry Tracing (`backend/src/modelmesh/core/telemetry.py`)

ModelMesh creates correlated spans across the full gateway execution path:

- `gateway.request` — logical request root span (`modelmesh.request_id`, `modelmesh.routing.strategy`, `modelmesh.final_provider`, `modelmesh.final_model`, `modelmesh.fallback_used`)
- `routing.select` — deterministic policy evaluation (`modelmesh.routing.candidate_count`, `modelmesh.routing.reason`)
- `provider.attempt` — emitted independently for every attempt (`modelmesh.provider`, `modelmesh.model`, `modelmesh.attempt_number`, `modelmesh.is_retry`, `modelmesh.is_fallback`, `modelmesh.outcome`, `modelmesh.failure_category`)
- `db.<operation>` — timed PostgreSQL span via `trace_db_operation()`
- `redis.<operation>` — timed Redis span via `trace_redis_operation()`

Context propagation helpers (`extract_trace_context` / `inject_trace_context`) follow the W3C Trace Context (`traceparent`) standard.

## 2. Prometheus Metrics (`GET /metrics`)

Bounded label cardinality is enforced strictly — `request_id`, `user_id`, and `api_key_id` are **never** attached as Prometheus labels.

| Metric | Type | Labels |
| --- | --- | --- |
| `modelmesh_requests_total` | Counter | `provider`, `model`, `status`, `fallback` |
| `modelmesh_request_duration_seconds` | Histogram | `provider`, `model` |
| `modelmesh_provider_latency_seconds` | Histogram | `provider`, `model` |
| `modelmesh_provider_attempts_total` | Counter | `provider`, `model`, `outcome`, `error_class` |
| `modelmesh_provider_errors_total` | Counter | `provider`, `model`, `error_class` |
| `modelmesh_fallback_attempts_total` | Counter | `from_provider`, `to_provider` |
| `modelmesh_tokens_total` | Counter | `provider`, `model`, `direction` |
| `modelmesh_cost_micro_usd_total` | Counter | `provider`, `model` |
| `modelmesh_budget_rejections_total` | Counter | `scope` |
| `modelmesh_rate_limit_hits_total` | Counter | `scope`, `metric` |
| `modelmesh_db_operation_duration_seconds` | Histogram | `operation` |
| `modelmesh_redis_operation_duration_seconds` | Histogram | `operation` |

## 3. Grafana Dashboard (`infra/grafana/dashboards/modelmesh-overview.json`)

Auto-provisioned dashboard covering:
1. Gateway Overview (request rate by status)
2. Provider Performance (attempts by provider & outcome)
3. Request Latency (`p50` / `p95` / `p99`)
4. Failure Analysis (errors by provider & class)
5. Token Consumption (input vs output)
6. Cost Analytics (estimated USD over 24h)
7. Fallback Behavior (`from_provider -> to_provider` transitions)

## 4. Model Benchmarking & Evaluation Safety (`modules/benchmarks/`)

`BenchmarkRunner` executes the **identical prompt dataset** against multiple providers/models via the unified `BaseProvider` interface, recording latency (`avg`, `p95`), error rate, token consumption, and `Decimal` estimated cost from the versioned `PricingCatalog`.

### Supported Deterministic Evaluators
- `exact_match` — strict trimmed match (case-insensitive by default)
- `keyword_coverage` — fraction of required keywords present
- `json_keys` — verifies valid JSON object output containing required schema keys
- `regex` — regex pattern match
- `classification` — normalized single-label classification accuracy

### Limitations of Subjective / LLM-as-a-Judge Evaluation
ModelMesh intentionally does **not** treat an LLM judge as ground truth:
- LLM judges exhibit position bias, verbosity bias, self-preference, and version drift across snapshots.
- Scores from non-deterministic judges are not reproducible across runs or comparable as objective benchmarks.
- Subjective quality evaluation (tone, helpfulness, nuance) should combine human review sets with deterministic guardrails (schema validity, grounded keyword/citation checks, exact-match tests) rather than automated judge scores alone.
