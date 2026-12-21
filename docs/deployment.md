# Deployment Guide

This guide documents deploying ModelMesh with Docker Compose (`infra/docker-compose.prod.yml`).

> **Note**: Always run behind a TLS-terminating reverse proxy (Caddy, Nginx, Traefik, or cloud ALB). Never expose PostgreSQL, Redis, or Prometheus ports publicly.

---

## 1. Required Environment Variables

Create a protected `.env` file on the host (never commit it). Production Compose fails fast (`:?`) if required values are missing:

```env
POSTGRES_DB=modelmesh
POSTGRES_USER=modelmesh
POSTGRES_PASSWORD=<strong-random-password>
REDIS_PASSWORD=<strong-random-password>
JWT_SECRET_KEY=<at-least-32-byte-random-secret>
API_KEY_HMAC_SECRET=<separate-32-byte-random-secret>
CORS_ALLOWED_ORIGINS=https://console.yourdomain.com
GRAFANA_ADMIN_USER=admin
GRAFANA_ADMIN_PASSWORD=<strong-random-password>
OPENAI_API_KEY=<optional-server-side-key>
GEMINI_API_KEY=<optional-server-side-key>
```

Generate secrets safely:
```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

---

## 2. Database Migrations & Seed

Bring up PostgreSQL & Redis first, then run Alembic migrations and the idempotent provider/model seed:

```bash
docker compose -f infra/docker-compose.prod.yml up -d postgres redis
docker compose -f infra/docker-compose.prod.yml run --rm backend alembic upgrade head
docker compose -f infra/docker-compose.prod.yml run --rm backend python -m modelmesh.cli.seed
```

Rollback one revision if needed:
```bash
docker compose -f infra/docker-compose.prod.yml run --rm backend alembic downgrade -1
```

---

## 3. Application Startup & Verification

```bash
docker compose -f infra/docker-compose.prod.yml up -d --build
docker compose -f infra/docker-compose.prod.yml ps
```

Health checks:
- Liveness: `GET /health/live` → `200 {"status": "ok"}`
- Readiness: `GET /health/ready` → `200 {"status": "ready", "checks": {"database": "ok", "redis": "ok"}}`
- Prometheus scrape (internal network only): `GET http://backend:8000/metrics`

---

## 4. Redis Configuration

- Append-Only File (`--appendonly yes`) enabled for durability across container restarts.
- Password authentication enforced via `--requirepass` in `docker-compose.prod.yml`.
- Isolated inside the `internal: true` Docker network (zero host port bindings).

---

## 5. Monitoring Setup

- **Prometheus** scrapes `backend:8000/metrics` every 15s and evaluates `infra/prometheus/alerts.yml`.
- **Grafana** binds to `127.0.0.1:3000` (SSH tunnel or reverse proxy with TLS) and auto-provisions the **ModelMesh Gateway Overview** dashboard.
- **OpenTelemetry Collector** (`infra/otel/otel-collector-config.yml`) is available under the dev compose `--profile observability` profile.

---

## 6. Upgrade & Rollback Procedure

1. Back up PostgreSQL (`pg_dump`).
2. Pull new commit/tag and build images.
3. Run `alembic upgrade head`.
4. Restart `backend` and `frontend` services and confirm `/health/ready` returns `200`.
5. Monitor Grafana error rate, latency p95, and fallback panels for 15 minutes.
