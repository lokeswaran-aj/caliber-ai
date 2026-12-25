# syntax=docker/dockerfile:1

FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim AS builder

ENV PYTHONUNBUFFERED=1
ENV UV_COMPILE_BYTECODE=1
ENV UV_LINK_MODE=copy

WORKDIR /app

# Copy uv workspace manifests first for dependency layer caching.
COPY pyproject.toml uv.lock ./
COPY packages/caliber-shared/pyproject.toml ./packages/caliber-shared/pyproject.toml
COPY apps/api/pyproject.toml ./apps/api/pyproject.toml
COPY apps/agent/pyproject.toml ./apps/agent/pyproject.toml

RUN uv sync --locked --no-dev --package caliber-api --no-install-workspace

# Copy shared + API source and Alembic migrations, then install non-editably.
COPY packages/caliber-shared/src ./packages/caliber-shared/src
COPY apps/api/src ./apps/api/src
COPY apps/api/alembic ./apps/api/alembic
COPY apps/api/alembic.ini ./apps/api/alembic.ini

RUN uv sync --locked --no-dev --package caliber-api --no-editable

# --- Production runtime stage ---
FROM python:3.13-slim-bookworm AS runner

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && adduser --disabled-password --gecos "" --home "/app" --shell "/sbin/nologin" --uid 10001 appuser

WORKDIR /app

COPY --from=builder --chown=appuser:appuser /app/.venv /app/.venv
COPY --from=builder --chown=appuser:appuser /app/apps/api/alembic /app/apps/api/alembic
COPY --from=builder --chown=appuser:appuser /app/apps/api/alembic.ini /app/apps/api/alembic.ini

ENV PATH="/app/.venv/bin:$PATH"
ENV PYTHONUNBUFFERED=1
ENV PORT=8080

USER appuser

EXPOSE 8080

CMD ["sh", "-c", "exec uvicorn caliber_api.main:app --host 0.0.0.0 --port ${PORT:-8080} --proxy-headers --forwarded-allow-ips='*'"]
