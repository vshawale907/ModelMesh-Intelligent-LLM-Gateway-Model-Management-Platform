# Development Setup Guide

> **Phase 0 Note**: Application packages (`backend/pyproject.toml`, `frontend/package.json`) and `infra/docker-compose.yml` will be added in **Phase 1** and **Phase 10**. This guide records the verified local workstation environment and the exact planned developer workflow.

---

## 1. Workstation Environment Audit (Observed 2026-12-21)

| Tool | Observed Status | Notes |
| --- | --- | --- |
| **Git** | `2.50.1.windows.1` | Ready (`main` branch initialized) |
| **Python (`python`)** | `3.11.3` | Default on PATH; `pip 22.3.1` |
| **Other Python (`py -0p`)** | `3.14` (default launcher), `3.13`, `3.11` | **Python 3.12 is not currently installed locally.** Docker/CI will target Python 3.12. |
| **Node.js / npm** | `v24.4.0` / `11.6.0` | Ready for Phase 10 frontend |
| **Docker** | `29.8.0` | Installed (daemon/config verification deferred to Phase 1) |
| **uv** | Not installed | Will use standard `python -m venv` + `pip` unless `uv` is later installed |

### Recommendation Before Phase 1
- Install **Python 3.12** locally to match Docker/CI exactly, **or** configure `requires-python = ">=3.11,<3.14"` in `backend/pyproject.toml` while pinning Docker and GitHub Actions to `3.12`. (Will confirm with user before Phase 1.)

---

## 2. Environment Configuration

Copy the template and replace placeholder values locally (never commit `.env`):

```powershell
Copy-Item .env.example .env
```

Generate strong random values for local secrets when Phase 1 starts:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

---

## 3. Planned Commands (Available Once Corresponding Phases Land)

### Backend (Phase 1+)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"

# Quality checks
ruff format --check src tests
ruff check src tests
mypy src tests
pytest

# Migrations (Phase 2+)
alembic upgrade head

# Run API locally
uvicorn modelmesh.main:app --reload --port 8000
```

### Infrastructure & Observability (Phase 1 / Phase 8)
```powershell
docker compose -f infra/docker-compose.yml up -d postgres redis
# With observability profile (Phase 8+):
docker compose -f infra/docker-compose.yml --profile observability up -d
```

### Frontend (Phase 10+)
```powershell
cd frontend
npm install
npm run dev
npm run typecheck
npm run lint
npm test
npm run build
```

---

## 4. Local Provider Options

- **Mock Provider** (`ENABLE_MOCK_PROVIDER=true`): Recommended for everyday development, deterministic fault simulation, and CI. Requires zero external API keys or network calls.
- **Ollama**: Run locally on `http://localhost:11434` for real local inference without cloud API spend.
- **OpenAI / Google Gemini**: Provide server-side keys in your local `.env` only when testing live adapters manually.
