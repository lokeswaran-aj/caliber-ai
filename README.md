# Caliber AI

Real-time English voice technical mock interview platform powered by **LiveKit Agents**, **Sarvam AI** (`saaras:v4` realtime STT, `sarvam-105b-conversations` LLM, and `bulbul:v4-flash` TTS), **Next.js + HeroUI v3 + Better Auth**, **FastAPI**, and **PostgreSQL**.

## Current Status

- **Module 1 (`voice-agent`) — Complete:** 3-phase voice interviewer (`IntroAgent` → `TechnicalInterviewerAgent` → `WrapUpAgent`) with code-owned state, per-topic dynamic instructions, over-budget pacing reminders, local-only `RecorderIO` audio capture (`record=False`, zero Cloud uploads), centered mono MP3 downmixing (48 kHz / 64 kbps), and audio-synced JSON session exports.
- **Module 2 (`web-auth-foundation`) — Complete:** Local Docker PostgreSQL, Next.js App Router + Tailwind CSS v4 + HeroUI v3 web app (`apps/web`) with Better Auth email/password auth and `EdDSA` JWT/JWKS, FastAPI backend (`apps/api`) with async SQLAlchemy (`psycopg`), Alembic baseline + Better Auth table guards, stateless `EdDSA` JWKS verification (`GET /health`, `GET /api/me`), and server-guarded `/dashboard`.
- **Module 3 (`resume-jd-intake`) — Complete:** Shared Pydantic contract & async GCS storage package (`packages/caliber-shared`), local Docker `redis` + `fake-gcs-server`, async ARQ background worker (`extract_resume_job`, `extract_job_description_job`, `generate_interview_plan_job`, `reap_stale_jobs`), Sarvam Document AI PDF extraction + Firecrawl URL scraping (with LinkedIn guard) + `sarvam-105b` two-step interview planner, idempotent Demo Quick-Fill presets, `/interviews/new` setup studio, and `/dashboard` Recent Interviews.
- **Module 4 (`live-interview-room`) — Complete:** Blind Zoom-style browser voice interview room (`PreCallLobby` with AI disclosure, versioned recording consent, live mic meter & speaker test; full-viewport `LiveInterviewStage` with `useVoiceAssistant()`, toggleable `CC` captions, mid-call device switcher, 60s fast Rejoin, and `InterviewCompleteView`), LiveKit token minting with embedded agent dispatch & `can_publish_data=False`, hidden `/internal/interviews/*` ownership handshake (`X-Internal-Secret`), `session_host=False`, 60s reconnect grace pausing the topic timer, and migration-first GCP deployment parity.

## Quick Start

### Prerequisites

- Python `>=3.12` and [`uv`](https://docs.astral.sh/uv/)
- Node.js `>=24` and [`pnpm`](https://pnpm.io/) (`pnpm@12`)
- Docker Desktop (for local PostgreSQL, Redis, and `fake-gcs-server`)
- [LiveKit CLI (`lk`)](https://docs.livekit.io/home/cli/cli-setup/) (for voice agent console/dev mode)
- A `SARVAM_API_KEY` (plus `FIRECRAWL_API_KEY` for job URL scraping and `LIVEKIT_*` for voice `dev` / room mode)

### 1. Environment & Dependencies

```bash
cp .env.example .env
# Fill in SARVAM_API_KEY, FIRECRAWL_API_KEY, LIVEKIT_*, a strong BETTER_AUTH_SECRET, and a strong INTERNAL_API_SECRET in .env
# (Keep LIVEKIT_AGENT_DEPLOYMENT=local in .env for local E2E testing with `lk agent dev --deployment local`.)
uv sync --all-packages
pnpm install
```

### 2. Start Local Services & Run Migrations

```bash
# Start local Postgres (5432), Redis (6379), and fake-gcs-server (4443)
docker compose up -d --wait postgres redis fake-gcs-server

# Create Better Auth tables (user, session, account, verification, jwks)
pnpm --filter web exec better-auth migrate --yes

# Apply Alembic migrations for app tables (keeps Better Auth tables untouched)
uv run --package caliber-api alembic -c apps/api/alembic.ini upgrade head
```

### 3. Run the Backend API, ARQ Worker & Web App

Run each process in its own terminal:

```bash
# FastAPI backend on http://localhost:8000 (/health, /api/me, /api/resumes, /api/job-descriptions, /api/demo/presets, /api/interviews)
uv run --directory apps/api fastapi dev

# ARQ background worker (Resume/JD extraction, Interview Plan generation, stale-job reaper)
uv run --package caliber-api arq caliber_api.worker.WorkerSettings

# Next.js web app on http://localhost:3000 (/, /sign-in, /sign-up, /dashboard, /interviews/new, /interviews/[id])
pnpm --filter web dev
```

### 4. Run the Voice Interviewer

```bash
# Talk directly in your terminal (mic & speakers; standalone fixture fallback; exports to .local_runs/)
lk agent console apps/agent/src/caliber_agent/server.py

# Run local worker with hot reload for live browser interviews (matches LIVEKIT_AGENT_DEPLOYMENT=local in .env)
lk agent dev --deployment local apps/agent/src/caliber_agent/server.py
```

*(Pass `--record` to `lk agent console` only if you also want raw LiveKit CLI files saved under `console-recordings/`.)*

## Tests, Linting & Builds

```bash
# Shared schemas & fake-gcs-server storage tests
uv run --package caliber-shared pytest packages/caliber-shared/tests -v

# Backend API & ARQ worker tests (offline + real-Postgres), Alembic drift check
uv run --package caliber-api pytest apps/api/tests -m "not live" -v
uv run --package caliber-api alembic -c apps/api/alembic.ini check

# Python lint & format across all packages
uv run ruff check packages/caliber-shared apps/api apps/agent && uv run ruff format --check packages/caliber-shared apps/api apps/agent

# Web app typecheck, lint & production build
# (Next.js build requires DATABASE_URL in .env or the environment; a placeholder URL works for CI)
pnpm --filter web typecheck && pnpm --filter web lint && pnpm --filter web build

# Voice agent fast offline tests (no network calls)
uv run --package caliber-agent pytest apps/agent/tests -m "not live" -v

# Voice agent full suite including live Sarvam LLM workflow tests (requires SARVAM_API_KEY)
uv run --package caliber-agent pytest apps/agent/tests -v
```

## GCP Deployment (Terraform + Cloud Build + LiveKit Cloud)

All services can be provisioned and torn down quickly in GCP via Terraform (`infra/terraform/`, remote state in GCS) and parallel Cloud Build (`infra/cloudbuild/build-images.yaml`):

- **Next.js (`apps/web`) & FastAPI (`apps/api`):** Cloud Run v2 (`min_instances = 1`) connected to Cloud SQL over the IAM-authenticated Unix socket (`/cloudsql/...`).
- **Custom Domains & Managed TLS:** Global External Application Load Balancer + Serverless NEGs + per-domain Google-managed SSL certificates routing `https://caliber.lokes.dev` (web) and `https://caliber.backend.lokes.dev` (API) with HTTP→HTTPS redirects (configured in `infra/terraform/environments/hackathon.tfvars`).
- **PostgreSQL 16:** Cloud SQL (`deletion_protection = false`, random name suffix to avoid GCP's 7-day instance name lock on rapid teardown/recreate, zero public authorized IPs).
- **Migrations:** Cloud Run Jobs (`caliber-<env>-migrate-auth` then `caliber-<env>-migrate-api`).
- **LiveKit Voice Agent (`apps/agent`):** Compute Engine VM (`n2-standard-2` on Container-Optimized OS) with native UDP/TCP WebRTC, 10-minute graceful drain, Cloud Logging, and outbound connection to LiveKit Cloud.
- **Remote State:** Stored safely in versioned GCS (`gs://caliber-ai-tfstate-<project_id>/caliber-ai/<env>/default.tfstate`) so state survives merging PRs and deleting git worktrees.

```bash
# Deploy or redeploy (defaults: ENVIRONMENT=hackathon, REGION=asia-south1)
./infra/scripts/deploy.sh

# Tear down the entire environment cleanly
./infra/scripts/destroy.sh
```

See [docs/deployment.md](./docs/deployment.md) for the complete operational runbook (redeploy options, secret rotation, Vercel DNS setup, SSL checks, troubleshooting, and teardown).

## Documentation

- [docs/deployment.md](./docs/deployment.md) — GCP Terraform deployment, custom domains, remote state, and teardown runbook
- [docs/intent/caliber-ai.md](./docs/intent/caliber-ai.md) — Problem statement, MVP scope, and non-goals
- [docs/architecture.md](./docs/architecture.md) — System architecture and design decisions
- [docs/code-map.md](./docs/code-map.md) — File-by-file repository map
- [spec/capability-map.md](./spec/capability-map.md) — Seven-module vertical build roadmap
- [spec/SPEC-voice-agent.md](./spec/SPEC-voice-agent.md) — Module 1 (`voice-agent`) specification
- [spec/SPEC-web-auth-foundation.md](./spec/SPEC-web-auth-foundation.md) — Module 2 (`web-auth-foundation`) specification
- [spec/SPEC-resume-jd-intake.md](./spec/SPEC-resume-jd-intake.md) — Module 3 (`resume-jd-intake`) specification
- [spec/SPEC-live-interview-room.md](./spec/SPEC-live-interview-room.md) — Module 4 (`live-interview-room`) specification
