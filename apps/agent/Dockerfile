# syntax=docker/dockerfile:1

FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim AS builder

ENV PYTHONUNBUFFERED=1
ENV UV_COMPILE_BYTECODE=1
ENV UV_LINK_MODE=copy

RUN apt-get update \
    && apt-get install -y --no-install-recommends gcc g++ python3-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy uv workspace manifests first for dependency layer caching.
COPY pyproject.toml uv.lock ./
COPY packages/caliber-shared/pyproject.toml ./packages/caliber-shared/pyproject.toml
COPY apps/agent/pyproject.toml ./apps/agent/pyproject.toml
COPY apps/api/pyproject.toml ./apps/api/pyproject.toml

RUN uv sync --locked --no-dev --package caliber-agent --no-install-workspace

# Copy shared + agent source and install non-editably into the virtual environment.
COPY packages/caliber-shared/src ./packages/caliber-shared/src
COPY apps/agent/src ./apps/agent/src

RUN uv sync --locked --no-dev --package caliber-agent --no-editable

# --- Production runtime stage ---
FROM python:3.13-slim-bookworm AS runner

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/* \
    && adduser --disabled-password --gecos "" --home "/app" --shell "/sbin/nologin" --uid 10001 appuser

WORKDIR /app

COPY --from=builder --chown=appuser:appuser /app/pyproject.toml /app/pyproject.toml
COPY --from=builder --chown=appuser:appuser /app/.venv /app/.venv

ENV PATH="/app/.venv/bin:$PATH"
ENV PYTHONUNBUFFERED=1
ENV HOME="/app"
ENV RUNS_DIR="/tmp/caliber_runs"

USER appuser

# Pre-download any LiveKit plugin assets as the runtime user so startup is offline-ready.
RUN python -m livekit.agents download-files

EXPOSE 8081

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD ["curl", "-fsS", "http://127.0.0.1:8081/"]

# Launch directly as PID 1 so SIGTERM triggers LiveKit's graceful drain without a wrapper shell.
CMD ["python", "-m", "caliber_agent", "start"]
