# Multi-stage production-ready Python 3.12 image running as a non-root user.
FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build

COPY pyproject.toml ./
COPY src ./src

RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --upgrade pip \
    && /opt/venv/bin/pip install .

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"

RUN groupadd --system --gid 10001 modelmesh \
    && useradd --system --uid 10001 --gid modelmesh --home-dir /app --shell /usr/sbin/nologin modelmesh

WORKDIR /app

COPY --from=builder /opt/venv /opt/venv
COPY --chown=modelmesh:modelmesh alembic.ini ./
COPY --chown=modelmesh:modelmesh alembic ./alembic
COPY --chown=modelmesh:modelmesh src ./src

USER modelmesh

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=3)" || exit 1

CMD ["uvicorn", "modelmesh.main:app", "--host", "0.0.0.0", "--port", "8000"]
