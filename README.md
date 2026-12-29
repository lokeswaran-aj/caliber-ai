# Caliber AI

**Realistic voice mock technical interviews tailored to your resume and target job description — with timestamped audio scoring, cross-round memory, and an expressive spoken coaching debrief, powered end-to-end by Sarvam AI.**

**[Try Live App](https://caliber.lokes.dev)** · **[Watch Demo Video](https://drive.google.com/file/d/1dz6JP6nOAYywsg19Z0LJ_ngd6wM2prYO/view?usp=sharing)** · **[API Health](https://caliber.backend.lokes.dev/health)**

---

## Try It in Under 60 Seconds

1. Open **[caliber.lokes.dev](https://caliber.lokes.dev)** and create a free account (email + password, no email verification required).
2. Click one of the built-in **Sarvam AI sample presets** (pre-loaded Resume + JD) — or upload your own Resume PDF and paste/upload a JD.
3. Pick a duration (**5 min** is fastest), allow microphone access, and run a live voice interview.
4. End the call to view your **0–100 rubric report**, click any evidence quote to jump to that exact second in the call recording, listen to **Sanchita's spoken coaching debrief**, and click **Retake (Round 2)** to see cross-interview memory probe your weak spots from Round 1.

---

## Powered End-to-End by Sarvam AI

Every AI step in Caliber AI runs on Sarvam AI, intentionally pairing low-latency models for live conversation with higher-expressiveness/reasoning models for async planning, evaluation, and coaching:

| Pipeline Stage | Sarvam Product / Model | Role in Caliber AI |
| --- | --- | --- |
| **Document Parsing** | **Sarvam Document AI (`extract`)** | Parses uploaded Resume & Job Description PDFs directly into structured JSON |
| **Interview Planning** | **`sarvam-105b`** | Extracts JDs from URLs/text and generates blind, tailored interview plans (topics, follow-up probes, nudge hints, STT keyterms, and prior memory probes) |
| **Live Speech-to-Text** | **`saaras:v4`** *(STT Realtime via LiveKit)* | Low-latency Indian English (`en-IN`) live transcription with domain `keyterms` boosting and barge-in |
| **Live Voice Interviewer** | **`sarvam-105b-conversations`** *(via LiveKit)* | Runs the multi-phase interviewer (`Intro` → `Technical` with adaptive nudges & pacing → `Candidate Q&A` → `Wrap-up`) |
| **Live Voice Synthesis** | **`bulbul:v4-flash`** *(WebSocket TTS)* | Ultra-low-latency streaming Indian English voice (`sanchita_en_social`) for responsive conversational turns |
| **Report & Memory Evaluation** | **`deepseekv4.1-flash-1214`** *(via Sarvam API)* | Grades transcripts against the rubric (0–100 + hire verdict), links quotes to audio timestamps, updates cross-interview memories, and drafts coaching lines |
| **Spoken Coaching Debrief** | **`bulbul:v4-pro`** *(REST TTS)* | Synthesizes an expressive post-interview coaching debrief (`sanchita_en_social` with `<happy>`, `<confused>`, `[SIGH]` inline tags) playable on the report page |

---

## Key Features

- **Blind, Resume- & JD-Grounded Interviews:** Builds a tailored interview brief from your resume and target role while keeping upcoming questions hidden from the candidate before and during the call.
- **Live Browser Voice Stage:** Zoom-style WebRTC interview room (LiveKit) with pre-call mic/speaker check, recording consent, toggleable live captions (`CC`), mid-call device switching, and 60-second fast rejoin that pauses the topic timer.
- **Honest Rubric Reports + Audio-Linked Evidence:** Evaluates every topic with a 0–100 score, hire verdict (`Strong Hire` → `No Hire`), rubric breakdown, ideal answers, and timestamped evidence moments that seek the private HTTP 206 call recording player directly to that turn.
- **Expressive Spoken Coaching Debrief (`bulbul:v4-pro`):** Automatically generates a < 1 minute spoken walkthrough by Sanchita right after each report, with deterministic score/verdict alignment, keyboard-accessible scrubber, speed controls (`1× / 1.25× / 1.5×`), and mutual exclusion with the call recording player.
- **Cross-Interview Memory & Round 2+ Retakes:** Tracks persistent skill gaps across sessions (`new`, `reinforced`, `resolved`), injects unresolved gaps into Round 2 interview plans as `memory_probe` topics, and displays score deltas vs. the previous round.

---

## Architecture Overview

```text
Next.js 16 (apps/web, Cloud Run)
  ├── Better Auth (EdDSA JWT/JWKS) + Same-Origin Audio Proxies (HTTP 206)
  └── LiveKit WebRTC Client ───────────────────────────────┐
                                                           ▼
FastAPI + ARQ Worker (apps/api, Cloud Run + Worker Pool)  LiveKit Agent VM (apps/agent, GCE COS)
  ├── PostgreSQL 16 (Cloud SQL)                            ├── saaras:v4 Realtime STT (en-IN)
  ├── Redis (Memorystore — ARQ queue & stale-job reaper)   ├── sarvam-105b-conversations LLM
  ├── GCS Private Bucket (PDFs, MP3 recordings, WAV debriefs) ├── bulbul:v4-flash Streaming TTS
  └── Sarvam Document AI, sarvam-105b, deepseekv4.1-flash, └── Centered mono MP3 capture + handoff
      bulbul:v4-pro REST TTS
```

---

## Local Quick Start

### Prerequisites

- Python `>=3.12` and [`uv`](https://docs.astral.sh/uv/)
- Node.js `>=24` and [`pnpm`](https://pnpm.io/) (`pnpm@12`)
- Docker Desktop (for local PostgreSQL 16, Redis 7, and `fake-gcs-server`)
- [LiveKit CLI (`lk`)](https://docs.livekit.io/home/cli/cli-setup/) (for voice agent console/dev mode)
- A `SARVAM_API_KEY` (plus `FIRECRAWL_API_KEY` for job URL scraping and `LIVEKIT_*` for live voice rooms)

### 1. Environment & Dependencies

```bash
cp .env.example .env
# Fill in SARVAM_API_KEY, FIRECRAWL_API_KEY, LIVEKIT_*, BETTER_AUTH_SECRET, and INTERNAL_API_SECRET
uv sync --all-packages
pnpm install
```

### 2. Start Local Services & Run Migrations

```bash
# Start local Postgres (5432), Redis (6379), and fake-gcs-server (4443)
docker compose up -d --wait postgres redis fake-gcs-server

# Create Better Auth tables (user, session, account, verification, jwks)
pnpm --filter web exec better-auth migrate --yes

# Apply Alembic migrations for app tables
uv run --package caliber-api alembic -c apps/api/alembic.ini upgrade head
```

### 3. Run the API, ARQ Worker, Web App & Voice Agent

Run each process in its own terminal:

```bash
# FastAPI backend (http://localhost:8000)
uv run --directory apps/api fastapi dev

# ARQ background worker (Resume/JD extraction, Interview Plan, Report Eval, Bulbul v4 Pro Debrief, Reaper)
uv run --package caliber-api arq caliber_api.worker.WorkerSettings

# Next.js web app (http://localhost:3000)
pnpm --filter web dev

# LiveKit voice agent (matches LIVEKIT_AGENT_DEPLOYMENT=local in .env)
lk agent dev --deployment local apps/agent/src/caliber_agent/server.py
```

---

## Tests, Linting & Builds

```bash
# Shared schemas & GCS storage tests
uv run --package caliber-shared pytest packages/caliber-shared/tests -v

# Backend API & ARQ worker tests (offline + real-Postgres), Alembic drift check
uv run --package caliber-api pytest apps/api/tests -m "not live" -v
uv run --package caliber-api alembic -c apps/api/alembic.ini check

# Python lint & format across all packages
uv run ruff check packages/caliber-shared apps/api apps/agent
uv run ruff format --check packages/caliber-shared apps/api apps/agent

# Web app tests, typecheck, lint & production build
pnpm --filter web test && pnpm --filter web typecheck && pnpm --filter web lint && pnpm --filter web build

# Voice agent fast offline tests (no network calls)
uv run --package caliber-agent pytest apps/agent/tests -m "not live" -v
```

---

## Production Deployment (GCP + Terraform + Cloud Build)

The live deployment at **[caliber.lokes.dev](https://caliber.lokes.dev)** runs on GCP (`asia-south1`) managed via Terraform (`infra/terraform/`) and parallel Cloud Build (`infra/cloudbuild/build-images.yaml`):

- **Web (`apps/web`) & API (`apps/api`):** Cloud Run v2 behind a Global External Application Load Balancer with Google-managed TLS (`caliber.lokes.dev` / `caliber.backend.lokes.dev`).
- **Background Worker (`caliber-hackathon-worker`):** Cloud Run v2 Worker Pool running ARQ jobs + 5-minute stale-job reaper.
- **Data & Storage:** Cloud SQL PostgreSQL 16 (Unix socket IAM auth), Memorystore Redis, private GCS bucket with 90-day lifecycle cleanup for `recordings/` and `debriefs/`.
- **LiveKit Voice Agent (`apps/agent`):** Dedicated Compute Engine VM (Container-Optimized OS) connected outbound to LiveKit Cloud with 10-minute graceful call drain.

```bash
# Build, migrate, and deploy
./infra/scripts/deploy.sh

# Tear down cleanly
./infra/scripts/destroy.sh
```

---

## Documentation

- [docs/architecture.md](./docs/architecture.md) — System architecture and design decisions
- [docs/deployment.md](./docs/deployment.md) — GCP Terraform deployment and operations runbook
- [docs/code-map.md](./docs/code-map.md) — File-by-file repository map
- [docs/intent/caliber-ai.md](./docs/intent/caliber-ai.md) — Problem statement, MVP scope, and non-goals
- [spec/capability-map.md](./spec/capability-map.md) — Vertical build roadmap
- [spec/SPEC-voice-agent.md](./spec/SPEC-voice-agent.md) — Module 1 (`voice-agent`)
- [spec/SPEC-web-auth-foundation.md](./spec/SPEC-web-auth-foundation.md) — Module 2 (`web-auth-foundation`)
- [spec/SPEC-resume-jd-intake.md](./spec/SPEC-resume-jd-intake.md) — Module 3 (`resume-jd-intake`)
- [spec/SPEC-live-interview-room.md](./spec/SPEC-live-interview-room.md) — Module 4 (`live-interview-room`)
- [spec/SPEC-recording-and-report.md](./spec/SPEC-recording-and-report.md) — Module 5 (`recording-and-report`)
- [spec/SPEC-memory-retakes.md](./spec/SPEC-memory-retakes.md) — Module 6 (`memory-retakes`)
