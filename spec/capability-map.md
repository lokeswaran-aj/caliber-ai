# Capability Map: Caliber AI (V1)

> Approved vertical-slice build order and module boundaries for the 5-day Sarvam Year-End Hackathon (Dec 25–30, 2026) and foundation for a future paid mock interview platform.
> Module 1 (`voice-agent`) de-risked LiveKit + Sarvam + local audio recording first. Every remaining module is a **vertical feature slice** (frontend + backend + DB/infra added strictly just-in-time when a feature actually uses it — zero speculative tables or unused services).

| # | Module ID | End-to-End Responsibility (FE + BE + DB/Infra added just-in-time) | Depends on | Target Day |
|---|---|---|---|---|
| 1 | `voice-agent` *(Done)* | Minimal root `uv` workspace (`apps/agent`), LiveKit Agents + Sarvam (`saaras:v4`, `sarvam-105b-conversations`, `bulbul:v4-flash`) 3-phase interviewer (`Intro → Technical → WrapUp`), static Resume + JD + sample memory fixture, local `RecorderIO` mono MP3 + timestamped session export | — | Day 1 (Dec 25) |
| 2 | `web-auth-foundation` *(Done)* | Docker Compose (`postgres`), `apps/web` (Next.js App Router + Tailwind v4 + HeroUI v3 + Better Auth w/ `pg.Pool` & `jwt` plugin, Axios + TanStack Query + React Hook Form + Zod, Sign Up / Sign In + protected Dashboard shell), `apps/api` (FastAPI + async SQLAlchemy + Alembic w/ Better Auth table guard + JWKS Bearer JWT verifier + `/health` & `/api/me`) | — | Day 2 (Dec 26) |
| 3 | `resume-jd-intake` *(Done)* | Docker Compose (`fake-gcs-server`, `redis:7-alpine`), `packages/caliber-shared` (`ExtractedResume`, `ExtractedJobDescription`, `InterviewBrief`, Doc AI schema helper, GCS-compatible `ObjectStorage`), `resumes` / `job_descriptions` / `interviews` tables, ARQ background worker, Resume & JD PDF extraction (Sarvam Document AI `extract`) + JD URL scraping (Firecrawl, blocking LinkedIn) + `sarvam-105b` dynamic interview plan generator, Demo Quick-Fill presets, Resume + JD setup & plan preview UI | `web-auth-foundation`, `voice-agent` | Day 2–3 |
| 4 | `live-interview-room` *(Done)* | LiveKit room creation + join/rejoin token + explicit agent dispatch (`apps/api`), blind pre-call mic/speaker check & Zoom-style LiveKit voice room UI (`apps/web`: visualizer, timer, mute, device switcher, toggleable `CC` captions, confirmed end call — no phase/topic indicator), `apps/agent` wired to fetch real `InterviewBrief` via `GET /internal/interviews/{id}/context` with 60s reconnect grace & `/ended` callback, plus GCP Terraform env/secret parity | `resume-jd-intake`, `voice-agent` | Day 3 |
| 5 | `recording-and-report` *(Done)* | `apps/agent` posts transcript/events to `POST /internal/interviews/{id}/complete` then streams `recording.mp3` directly to GCS via signed upload URL (`POST /internal/interviews/{id}/recording/upload-url` + `/finalize`), `transcript_turns` / `interview_events` / `interview_reports` tables, ARQ `sarvam-105b` evaluation job with >=50% session eligibility gate (nudge/stuck counts, grounded timestamps, verbatim quotes, ideal answers, rubric), Dashboard history + Report Page with clickable timestamp-synced HTML5 audio player | `live-interview-room` | Day 4 |
| 6 | `memory-retakes` *(Done)* | `user_memories` table + `interviews` retake lineage (`parent_interview_id`, `round_number`), post-call mistake extraction & mastery-gated resolution in `evaluate_interview_job`, planner injects active memories as `memory_probe` topics + `InterviewBrief.past_mistakes` (with `memory_id` agent matching), `POST /api/interviews/{id}/retake` & `/api/memories` CRUD, Report retake/score-delta/memory-impact UI & Dashboard mistake-progress ledger | `recording-and-report` | Day 4–5 |
| 7 | `gcp-deploy` | Production Dockerfiles (`web`, `api`, `worker`, `agent`), production CSP/HSTS headers, GCP Cloud SQL + GCS + Cloud Run + Agent deployment, live end-to-end smoke test | `memory-retakes` | Day 5 (Dec 30) |

## Build Order

`voice-agent` → `web-auth-foundation` → `resume-jd-intake` → `live-interview-room` → `recording-and-report` → `memory-retakes` → `gcp-deploy`

## Module Specs Index

- `voice-agent` → [SPEC-voice-agent.md](./SPEC-voice-agent.md) *(shipped)*
- `web-auth-foundation` → [SPEC-web-auth-foundation.md](./SPEC-web-auth-foundation.md) *(shipped)*
- `resume-jd-intake` → [SPEC-resume-jd-intake.md](./SPEC-resume-jd-intake.md) *(shipped)*
- `live-interview-room` → [SPEC-live-interview-room.md](./SPEC-live-interview-room.md) *(shipped)*
- `recording-and-report` → [SPEC-recording-and-report.md](./SPEC-recording-and-report.md) *(shipped)*
- `memory-retakes` → [SPEC-memory-retakes.md](./SPEC-memory-retakes.md) *(shipped)*
- `gcp-deploy` → `spec/SPEC-gcp-deploy.md` *(upcoming)*

## Stretch Modules (Deferred Until Core V1 Ships)

- `dsa-code-editor` — Interactive coding round editor paired with the voice interviewer
- `bulbul-v4-pro-debrief` *(Done)* — Async expressive spoken coaching summary on the report page using `bulbul:v4-pro` (`sanchita_en_social`)
