# System Architecture — Caliber AI

> Living architecture reference designed so every feature has one obvious owner and one clear place in the repo.
> Services, tables, and shared packages are introduced **strictly just-in-time** in the vertical slice that first uses them (see [capability-map.md](../spec/capability-map.md)).

## 1. Ownership & Boundaries

| Component | Path | Introduced In | Owns | Does NOT Own |
|---|---|---|---|---|
| **Voice Agent** | `apps/agent` | Module 1 (`voice-agent`) | LiveKit Agents worker, Sarvam STT/LLM/TTS, 3-phase interview handoffs & prompts, `RecorderIO` audio capture & session export | Direct PostgreSQL access (reads static fixture standalone; calls `apps/api` internal HTTP hooks starting in Modules 4–5) |
| **Web App** | `apps/web` | Module 2 (`web-auth-foundation`) | Next.js App Router UI, Tailwind v4, HeroUI v3, Better Auth (`/api/auth/*`) + JWKS, browser LiveKit voice room & report UI | App domain DB queries, LLM prompts, bucket writes |
| **API & Worker** | `apps/api` | Module 2 (`web-auth-foundation`; ARQ worker in Module 3) | FastAPI app, PostgreSQL app tables (SQLAlchemy + Alembic), JWKS JWT verification, Sarvam Document AI extraction, Firecrawl JD scraping, `sarvam-105b` planning & evaluation, LiveKit room tokens & dispatch, Redis ARQ background jobs | Live WebRTC voice loop, Better Auth tables |
| **Shared Python** | `packages/caliber-shared` | Module 3 (`resume-jd-intake`) | Cross-service Pydantic contracts extracted from real Module 1 outputs + `ObjectStorage` bucket helper (GCS / `fake-gcs-server`) | Business logic, DB models |

## 2. System Flow (Full V1 Target)

```
Candidate Browser (apps/web)
  │
  ├─ 1. Sign in via Better Auth (/api/auth/*) → receives session + short-lived EdDSA JWT  [Module 2]
  ├─ 2. Upload Resume PDF + JD (URL / PDF / text, or Demo Preset) → apps/api (202 Accepted) [Module 3]
  │     └─ stores uploaded PDFs in bucket → ARQ worker runs Sarvam Document AI extract / Firecrawl + sarvam-105b
  │     └─ reads active user_memories [Module 6] → ARQ worker runs Sarvam 105B to generate InterviewBrief JSON
  ├─ 3. Click "Join Interview" (with consent) → apps/api mints LiveKit token embedding RoomConfiguration agent dispatch [Module 4]
  │     └─ LiveKit creates per-attempt room on candidate connect & dispatches apps/agent; agent marks row in_progress via /internal/interviews/{id}/started
  ├─ 4. Live WebRTC audio ↔ LiveKit Cloud ↔ apps/agent                                    [Modules 1 & 4]
  │     ├─ Agent loads InterviewBrief (local fixture standalone; /internal/interviews/{id}/context in Module 4+)
  │     ├─ session_host=False + can_publish_data=False + text_input=False prevent client plan/tool-result leaks
  │     ├─ IntroAgent → TechnicalInterviewerAgent (advance_topic) → WrapUpAgent
  │     ├─ Pipeline: Sarvam STTRealtime (saaras:v4) → sarvam-105b-conversations → bulbul:v4-flash
  │     ├─ 60s reconnect grace window pauses topic timer on drop and resumes smoothly on fast Rejoin
  │     └─ RecorderIO records mixed user + agent audio on one absolute timeline
  ├─ 5. Call ends (on_session_end):                                                       [Modules 1 & 5]
  │     └─ Agent exports mono MP3 + timestamped transcript JSON (local in Module 1; bucket + /complete in Module 5)
  ├─ 6. apps/api saves transcript + enqueues Redis (ARQ) evaluation job                   [Modules 5 & 6]
  │     ├─ Pass 1 (sarvam-105b): Rubric scores, nudge/stuck counts, timestamped moments, ideal answers  [Module 5]
  │     └─ Pass 2 (sarvam-105b): Upsert user_memories (track repeated mistakes & mark resolved ones)    [Module 6]
  └─ 7. Report Page: plays recorded audio from bucket; clicking any transcript turn or mistake seeks to exact offset_sec  [Module 5]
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

## 4. Database Ownership (Added Strictly Just-in-Time)

- **Managed by Better Auth (`apps/web`, introduced in Module 2):** `user`, `session`, `account`, `verification`, `jwks`
- **Managed by SQLAlchemy + Alembic (`apps/api`, added only in the module that uses each table):**
  1. `resumes` *(Module 3)* — uploaded PDF key, async status, structured `ExtractedResume` JSONB
  2. `job_descriptions` *(Module 3)* — URL/PDF/text/demo source, optional PDF key, raw text/Markdown, async status, structured `ExtractedJobDescription` JSONB
  3. `interviews` *(Module 3, extended in Modules 4–5)* — `resume_id`, `job_description_id`, role, company, duration, status, `interview_plan_json` (`InterviewBrief`), and later LiveKit room, `audio_gcs_key`, `audio_started_at`, `duration_sec`
  4. `transcript_turns` *(Module 5)* — `turn_index`, `speaker`, `content`, `start_offset_sec`, `end_offset_sec`, `topic_id`
  5. `interview_events` *(Module 5)* — phase/topic boundary markers (`topic_start`, `topic_end`, `phase_change`) with `offset_sec`
  6. `interview_reports` *(Module 5)* — overall score, hiring signal, summary, `nudge_count`, `stuck_count`, dimensions JSON, per-question reviews (with ideal answers & timestamps) JSON
  7. `user_memories` *(Module 6)* — `topic`, `mistake_summary`, `expected_concept`, `status` (`active` / `improving` / `resolved`), `times_seen`, `last_interview_id`

> **Important Alembic Guard (Module 2):** `apps/api/src/caliber_api/db.py` defines `BETTER_AUTH_TABLES`, `alembic_include_name`, and `alembic_include_object` (imported by `apps/api/alembic/env.py`) to exclude Better Auth's tables (`user`, `session`, `account`, `verification`, `jwks`) so Alembic never drops, creates, or alters auth tables — even when Module 3 adds FK references to `user.id` (`text`, not `uuid`). Always run Better Auth migrations before Alembic migrations on a fresh database.
>
> **Privacy / DPDP note (Module 3+):** Before storing candidate resumes and voice recordings for real users in Modules 3–5, add explicit consent and deletion handling aligned with India's DPDP Act.

## 5. Local Dev vs. GCP Production Parity

| Concern | Local Dev | GCP Production (Module 7) | Introduced In |
|---|---|---|---|
| PostgreSQL | Docker `postgres:16-alpine` | Cloud SQL for PostgreSQL | Module 2 |
| Web (`apps/web`) | `pnpm --filter web dev` | Cloud Run | Module 2 |
| API (`apps/api`) | `uv run --directory apps/api fastapi dev` | Cloud Run | Module 2 |
| Object Bucket | Docker `fsouza/fake-gcs-server` (`STORAGE_EMULATOR_HOST`) | Google Cloud Storage (`gs://...`) | Module 3 |
| LiveKit Room | LiveKit Cloud (dev project) | LiveKit Cloud | Modules 1 & 4 |
| Voice Agent (`apps/agent`) | `lk agent dev --deployment local apps/agent/src/caliber_agent/server.py` | GCP Compute Engine VM (or LiveKit Cloud Agents) | Modules 1 & 4 |
| Redis + Worker | Docker `redis:7-alpine` + `uv run --package caliber-api arq` | Memorystore / Redis + Cloud Run worker | Module 3 |
