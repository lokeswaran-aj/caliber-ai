# Caliber AI

Real-time English voice technical mock interview platform powered by **LiveKit Agents**, **Sarvam AI** (`saaras:v4` realtime STT, `sarvam-105b-conversations` LLM, and `bulbul:v4-flash` TTS), **Next.js + HeroUI v3 + Better Auth**, **FastAPI**, and **PostgreSQL**.

## Current Status

- **Module 1 (`voice-agent`) — Complete:** 3-phase voice interviewer (`IntroAgent` → `TechnicalInterviewerAgent` → `WrapUpAgent`) with code-owned state, per-topic dynamic instructions, over-budget pacing reminders, local-only `RecorderIO` audio capture (`record=False`, zero Cloud uploads), centered mono MP3 downmixing (48 kHz / 64 kbps), and audio-synced JSON session exports.
- **Module 2 (`web-auth-foundation`) — Complete:** Local Docker PostgreSQL, Next.js App Router + Tailwind CSS v4 + HeroUI v3 web app (`apps/web`) with Better Auth email/password auth and `EdDSA` JWT/JWKS, FastAPI backend (`apps/api`) with async SQLAlchemy (`psycopg`), Alembic baseline + Better Auth table guards, stateless `EdDSA` JWKS verification (`GET /health`, `GET /api/me`), and server-guarded `/dashboard`.

## Quick Start

### Prerequisites

- Python `>=3.12` and [`uv`](https://docs.astral.sh/uv/)
- Node.js `>=24` and [`pnpm`](https://pnpm.io/) (`pnpm@12`)
- Docker Desktop (for local PostgreSQL)
- [LiveKit CLI (`lk`)](https://docs.livekit.io/home/cli/cli-setup/) (for voice agent console/dev mode)
- A `SARVAM_API_KEY` (and `LIVEKIT_URL` / `LIVEKIT_API_KEY` / `LIVEKIT_API_SECRET` for `dev` / room mode)

### 1. Environment & Dependencies

```bash
cp .env.example .env
# Fill in SARVAM_API_KEY (and LIVEKIT_* for voice dev mode) and a strong BETTER_AUTH_SECRET in .env
uv sync --all-packages
pnpm install
```

### 2. Start PostgreSQL & Run Migrations

```bash
# Start local Postgres on 127.0.0.1:5432
docker compose up -d --wait postgres

# Create Better Auth tables (user, session, account, verification, jwks)
pnpm --filter web exec better-auth migrate --yes

# Apply Alembic migrations for app tables (keeps Better Auth tables untouched)
uv run --package caliber-api alembic -c apps/api/alembic.ini upgrade head
```

### 3. Run the Web App & Backend API

Run each server in its own terminal:

```bash
# FastAPI backend on http://localhost:8000 (GET /health, GET /api/me)
uv run --directory apps/api fastapi dev

# Next.js web app on http://localhost:3000 (/, /sign-in, /sign-up, /dashboard)
pnpm --filter web dev
```

### 4. Run the Voice Interviewer

```bash
# Talk directly in your terminal (mic & speakers; exports recording.mp3 + session_export.json to .local_runs/)
lk agent console apps/agent/src/caliber_agent/server.py

# Run local worker with hot reload against LiveKit Cloud or a self-hosted LiveKit server
lk agent dev apps/agent/src/caliber_agent/server.py
```

*(Pass `--record` to `lk agent console` only if you also want raw LiveKit CLI files saved under `console-recordings/`.)*

## Tests, Linting & Builds

```bash
# Backend API tests, Alembic drift check, lint & format
uv run --package caliber-api pytest apps/api/tests -v
uv run --package caliber-api alembic -c apps/api/alembic.ini check
uv run --package caliber-api ruff check apps/api/ && uv run --package caliber-api ruff format --check apps/api/

# Web app typecheck, lint & production build
# (Next.js build requires DATABASE_URL in .env or the environment; a placeholder URL works for CI)
pnpm --filter web typecheck && pnpm --filter web lint && pnpm --filter web build

# Voice agent fast offline tests (no network calls) + lint & format
uv run --package caliber-agent pytest apps/agent/tests -m "not live" -v
uv run --package caliber-agent ruff check apps/agent/ && uv run --package caliber-agent ruff format --check apps/agent/

# Voice agent full suite including live Sarvam LLM workflow tests (requires SARVAM_API_KEY)
uv run --package caliber-agent pytest apps/agent/tests -v
```

## Documentation

- [docs/intent/caliber-ai.md](./docs/intent/caliber-ai.md) — Problem statement, MVP scope, and non-goals
- [docs/architecture.md](./docs/architecture.md) — System architecture and design decisions
- [docs/code-map.md](./docs/code-map.md) — File-by-file repository map
- [spec/capability-map.md](./spec/capability-map.md) — Seven-module vertical build roadmap
- [spec/SPEC-voice-agent.md](./spec/SPEC-voice-agent.md) — Module 1 (`voice-agent`) specification
- [spec/SPEC-web-auth-foundation.md](./spec/SPEC-web-auth-foundation.md) — Module 2 (`web-auth-foundation`) specification
