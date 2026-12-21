# Environment Variable Reference

All runtime configuration is loaded from environment variables (or a local, uncommitted `.env` file) and validated via Pydantic Settings (`backend/src/modelmesh/core/config.py`, Phase 1).

Sensitivity levels:
- **Public**: Safe to expose in docs or frontend bundles.
- **Internal**: Non-secret operational config; do not expose unnecessarily to clients.
- **Secret**: Never commit, never log, never expose to frontend clients.

---

## Application

| Variable | Default | Sensitivity | Description |
| --- | --- | --- | --- |
| `APP_NAME` | `ModelMesh` | Public | Application display name |
| `APP_ENV` | `development` | Internal | `development` \| `testing` \| `staging` \| `production` (controls fail-fast checks) |
| `APP_DEBUG` | `false` | Internal | Enable debug behavior (must be `false` in production) |
| `APP_HOST` | `0.0.0.0` | Internal | Uvicorn bind address |
| `APP_PORT` | `8000` | Internal | Uvicorn listen port |
| `LOG_LEVEL` | `INFO` | Internal | `DEBUG` \| `INFO` \| `WARNING` \| `ERROR` |
| `LOG_FORMAT` | `json` | Internal | `json` (default) or `console` |
| `API_V1_PREFIX` | `/api/v1` | Public | Management API path prefix |
| `CORS_ALLOWED_ORIGINS` | `http://localhost:5173` | Internal | Comma-separated allowed browser origins (never `*` with credentials) |

## Database (PostgreSQL)

| Variable | Default | Sensitivity | Description |
| --- | --- | --- | --- |
| `POSTGRES_DB` | `modelmesh` | Internal | Database name (Compose) |
| `POSTGRES_USER` | `modelmesh` | Internal | Database username (Compose) |
| `POSTGRES_PASSWORD` | _(required)_ | **Secret** | Database password (Compose) |
| `DATABASE_URL` | _(required)_ | **Secret** | Async SQLAlchemy DSN (`postgresql+asyncpg://...`) |
| `DATABASE_POOL_SIZE` | `10` | Internal | SQLAlchemy connection pool size |
| `DATABASE_MAX_OVERFLOW` | `20` | Internal | Extra connections above pool size |
| `DATABASE_ECHO` | `false` | Internal | Log SQL statements (keep `false` outside local debugging) |

## Redis

| Variable | Default | Sensitivity | Description |
| --- | --- | --- | --- |
| `REDIS_URL` | `redis://localhost:6379/0` | **Secret** (if auth enabled) | Async Redis connection URL |
| `REDIS_KEY_PREFIX` | `modelmesh` | Internal | Namespace prefix for all Redis keys |

## Authentication, Security & Privacy

| Variable | Default | Sensitivity | Description |
| --- | --- | --- | --- |
| `JWT_SECRET_KEY` | _(required)_ | **Secret** | Min 32-byte random secret for JWT signing |
| `JWT_ALGORITHM` | `HS256` | Internal | JWT signing algorithm |
| `JWT_ACCESS_TOKEN_EXPIRE_MINUTES` | `30` | Internal | Access token lifetime |
| `JWT_REFRESH_TOKEN_EXPIRE_DAYS` | `7` | Internal | Refresh token lifetime |
| `API_KEY_HMAC_SECRET` | _(required)_ | **Secret** | Separate min 32-byte secret for HMAC-SHA256 API key hashing |
| `API_KEY_PREFIX` | `mm_live` | Public | Prefix for generated developer API keys |
| `PROVIDER_ALLOWED_HOSTS` | `localhost,127.0.0.1,ollama` | Internal | Allowlisted hosts for custom/self-hosted provider base URLs |
| `ALLOW_PRIVATE_PROVIDER_HOSTS` | `true` (dev only) | Internal | Permit private IPs for allowlisted hosts; set `false` in locked-down cloud deployments |
| `LOG_PROMPT_CONTENT` | `false` | Internal | Store/log prompt contents (keep `false` by default) |
| `LOG_RESPONSE_CONTENT` | `false` | Internal | Store/log completion contents (keep `false` by default) |
| `MAX_REQUEST_BODY_BYTES` | `2097152` (2 MiB) | Internal | Reject oversized HTTP request bodies |

## LLM Providers

| Variable | Default | Sensitivity | Description |
| --- | --- | --- | --- |
| `OPENAI_API_KEY` | _(empty)_ | **Secret** | OpenAI API key |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | Internal | OpenAI base URL |
| `GEMINI_API_KEY` | _(empty)_ | **Secret** | Google Gemini API key |
| `GEMINI_BASE_URL` | `https://generativelanguage.googleapis.com/v1beta` | Internal | Gemini API base URL |
| `ANTHROPIC_API_KEY` | _(empty)_ | **Secret** | Anthropic API key (optional later phase) |
| `ANTHROPIC_BASE_URL` | `https://api.anthropic.com/v1` | Internal | Anthropic base URL |
| `OLLAMA_BASE_URL` | `http://localhost:11434` | Internal | Local Ollama server base URL |
| `ENABLE_MOCK_PROVIDER` | `true` | Internal | Enable deterministic Mock provider (disable in strict prod if undesired) |

## Routing & Resilience

| Variable | Default | Sensitivity | Description |
| --- | --- | --- | --- |
| `DEFAULT_PROVIDER_TIMEOUT_SECONDS` | `30` | Internal | Per-attempt HTTP timeout |
| `DEFAULT_RETRY_MAX_ATTEMPTS` | `2` | Internal | Retries after initial attempt for retryable failures |
| `DEFAULT_RETRY_BASE_DELAY_SECONDS` | `0.5` | Internal | Initial backoff base delay |
| `DEFAULT_RETRY_MAX_DELAY_SECONDS` | `8.0` | Internal | Backoff ceiling |
| `CIRCUIT_BREAKER_FAILURE_THRESHOLD` | `5` | Internal | Failures required to open circuit |
| `CIRCUIT_BREAKER_RECOVERY_SECONDS` | `30` | Internal | Wait before transitioning `OPEN` -> `HALF_OPEN` |
| `CIRCUIT_BREAKER_HALF_OPEN_MAX_CALLS` | `2` | Internal | Probe calls permitted in `HALF_OPEN` |

## Rate Limiting & Budgets

| Variable | Default | Sensitivity | Description |
| --- | --- | --- | --- |
| `RATE_LIMIT_ENABLED` | `true` | Internal | Enable Redis rate limiter |
| `DEFAULT_RATE_LIMIT_RPM` | `60` | Internal | Default requests per minute per API key/org |
| `DEFAULT_RATE_LIMIT_TPM` | `100000` | Internal | Default tokens per minute per API key/org |
| `BUDGET_ENFORCEMENT_ENABLED` | `true` | Internal | Enable pre-flight reservation & hard/soft checks |
| `BUDGET_RESERVATION_TTL_SECONDS` | `120` | Internal | TTL before stale reservation can be reclaimed |

## Observability

| Variable | Default | Sensitivity | Description |
| --- | --- | --- | --- |
| `OTEL_ENABLED` | `false` | Internal | Enable OpenTelemetry OTLP export |
| `OTEL_SERVICE_NAME` | `modelmesh-gateway` | Internal | OTel `service.name` |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `http://localhost:4317` | Internal | OTLP collector endpoint |
| `PROMETHEUS_ENABLED` | `true` | Internal | Expose Prometheus metrics endpoint |
| `PROMETHEUS_METRICS_PATH` | `/metrics` | Internal | Metrics scrape path |

## Frontend

| Variable | Default | Sensitivity | Description |
| --- | --- | --- | --- |
| `VITE_API_BASE_URL` | `http://localhost:8000` | Public | Backend API base URL compiled into frontend bundle |
