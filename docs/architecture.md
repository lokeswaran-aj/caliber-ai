# System Architecture — Caliber AI

> Living architecture reference designed so every feature has one obvious owner and one clear place in the repo.

## 1. Ownership & Boundaries

| Component | Path | Owns | Does NOT Own |
|---|---|---|---|
| **Voice Agent** *(Module 1 — built first)* | `apps/agent` | LiveKit Agents worker, Sarvam STT/LLM/TTS, 3-phase interview handoffs & prompts, `RecorderIO` audio capture & local session export | Direct PostgreSQL access (reads static fixture in Module 1; calls `apps/api` internal HTTP hooks once API is added) |
| **Shared Python** *(introduced in Module 2)* | `packages/caliber-shared` | Cross-service Pydantic contracts extracted from real Module 1 outputs + `ObjectStorage` bucket helper (GCS / `fake-gcs-server`) | Business logic, DB models |
| **API & Worker** *(Modules 2–4)* | `apps/api` | PostgreSQL app tables (SQLAlchemy + Alembic), Redis ARQ jobs, Resume parsing, `sarvam-105b` planning & evaluation, user memory, LiveKit room tokens & dispatch | Live WebRTC voice loop |
| **Web App** *(Modules 5–6)* | `apps/web` | Next.js App Router UI, HeroUI v3, Zustand store, Better Auth (`/api/auth/*`) + JWKS | App domain DB queries, LLM prompts, bucket writes |

## 2. System Flow

```
Candidate Browser (apps/web)
  │
  ├─ 1. Sign in via Better Auth (/api/auth/*) → receives session + short-lived JWT
  ├─ 2. Upload Resume PDF + JD → apps/api (Bearer JWT verified via Better Auth JWKS)
  │     └─ stores PDF in bucket → Sarvam Document AI parses Markdown
  │     └─ reads active user_memories → Sarvam 105B generates interview brief/plan JSON
  ├─ 3. Click "Start Interview" → apps/api creates LiveKit room + dispatches agent → returns LiveKit token
  ├─ 4. Live WebRTC audio ↔ LiveKit Cloud ↔ apps/agent
  │     ├─ Agent loads interview brief (static fixture in Module 1; /internal/interviews/{id}/context in Module 2+)
  │     ├─ IntroAgent → TechnicalInterviewerAgent (advance_topic) → WrapUpAgent
  │     ├─ Pipeline: Sarvam STTRealtime (saaras:v4) → sarvam-105b-conversations → bulbul:v4-flash
  │     └─ RecorderIO records mixed user + agent audio on one absolute timeline
  ├─ 5. Call ends (on_session_end):
  │     ├─ Agent exports recorded audio + timestamped transcript JSON (local in Module 1; bucket + apps/api in Module 2+)
  ├─ 6. apps/api saves transcript + enqueues Redis (ARQ) evaluation job
  │     ├─ Pass 1 (sarvam-105b): Rubric scores, nudge/stuck counts, timestamped moments, ideal answers
  │     └─ Pass 2 (sarvam-105b): Upsert user_memories (track repeated mistakes & mark resolved ones)
  └─ 7. Report Page: plays recorded audio from bucket; clicking any transcript turn or mistake seeks to exact offset_sec
```

## 3. Core Voice-AI Design Principles

1. **Live tools control flow, never analytics:** During the call, the agent only exposes flow-control tools (`start_technical_round`, `advance_topic`, `end_interview`) so zero analytics round-trips add voice latency. All counting of nudges, stuck moments, timestamps, and ideal answers happens post-call on the full transcript via `sarvam-105b`.
2. **Pre-compute before joining the room:** Resume parsing, memory lookup, and interview planning finish *before* the LiveKit room opens, keeping live context small and first-turn latency low.
3. **LiveKit + Sarvam pipeline (verified against installed SDK & official docs):**
   - **STT:** `sarvam.STTRealtime` (`saaras:v4`, `stream_type="fast"`, `endpointing="vad"`, `vad_min_silence_ms=250`, tightened noise thresholds `0.7 / 250ms`, and `keyterms` from the resume/JD) so Sarvam finalizes chunks quickly while filtering clicks/coughs.
   - **LLM:** `sarvam.LLM(model="sarvam-105b-conversations")` — real-time conversational variant without slow pre-reply reasoning stalls.
   - **TTS:** `sarvam.TTS(model="bulbul:v4-flash", pace=1.1, ...)` + `tts.prewarm()` inside the job entrypoint.
   - **Turn Detection & VAD:** Local Silero VAD (`inference.VAD(model="silero", ...)`) + pinned local `inference.TurnDetector(version="v1-mini")` with `endpointing` (`min_delay=1.1s`, `max_delay=3.5s`) and VAD interruption recovery. LiveKit owns turn boundaries so Sarvam's server-side ~15–18s `is_hard_cut` flushes never interrupt long technical answers, while `v1-mini` behaves identically across `dev`, `console`, and self-hosted `start`.
   - **Local-only Recording:** `session.start(..., record=False)` disables LiveKit Cloud observability uploads; a local `RecorderIO` attached before the opening greeting captures mixed call audio and exports centered mono MP3 (`48 kHz / 64 kbps`) + `session_export.json` in `on_session_end` via `asyncio.to_thread()`.
4. **Audio-timestamp sync math:**
   - `RecorderIO` timestamps recording start (`audio_recording_started_at`).
   - Every `ChatMessage` records `started_speaking_at` and `stopped_speaking_at`.
   - Stored turn offsets: `offset_sec = max(0.0, started_speaking_at - audio_recording_started_at)`.

## 4. Database Ownership (Introduced in Modules 2 & 5)

- **Managed by Better Auth (`apps/web`):** `user`, `session`, `account`, `verification`, `jwks`
- **Managed by SQLAlchemy + Alembic (`apps/api`):**
  1. `resumes` — uploaded PDF key, parsed Markdown, structured JSON
  2. `interviews` — role, JD, status, `interview_plan_json`, LiveKit room, `audio_gcs_key`, `audio_started_at`, `duration_sec`
  3. `transcript_turns` — `turn_index`, `speaker`, `content`, `start_offset_sec`, `end_offset_sec`, `topic_id`
  4. `interview_events` — phase/topic boundary markers (`topic_start`, `topic_end`, `phase_change`) with `offset_sec`
  5. `interview_reports` — overall score, hiring signal, summary, `nudge_count`, `stuck_count`, dimensions JSON, per-question reviews (with ideal answers & timestamps) JSON
  6. `user_memories` — `topic`, `mistake_summary`, `expected_concept`, `status` (`active` / `improving` / `resolved`), `times_seen`, `last_interview_id`

> **Important Alembic Guard:** `apps/api/alembic/env.py` explicitly excludes Better Auth's tables from autogenerate so Alembic never touches auth tables.

## 5. Local Dev vs. GCP Production Parity

| Concern | Local Dev (Docker Compose) | GCP Production |
|---|---|---|
| PostgreSQL | `postgres:16-alpine` | Cloud SQL for PostgreSQL |
| Redis | `redis:7-alpine` | Memorystore / Redis container |
| Object Bucket | `fsouza/fake-gcs-server` (`STORAGE_EMULATOR_HOST`) | Google Cloud Storage (`gs://...`) |
| Web (`apps/web`) | `pnpm --filter web dev` | Cloud Run |
| API + Worker (`apps/api`) | `uv run fastapi dev` + `uv run arq` | Cloud Run |
| LiveKit Room | LiveKit Cloud (dev project) | LiveKit Cloud |
| Voice Agent (`apps/agent`) | `lk agent dev apps/agent/src/caliber_agent/server.py` | GCP Compute Engine VM (or LiveKit Cloud Agents) |
