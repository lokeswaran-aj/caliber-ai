# Capability Map: Caliber AI (V1)

> Approved build order and module boundaries for the 5-day Sarvam Year-End Hackathon (Dec 25–30, 2026) and foundation for a future paid mock interview platform.
> We start with **`voice-agent`** first (`apps/agent` inside the root `uv` workspace) so we de-risk LiveKit + Sarvam + audio recording on Day 1, inspect real LiveKit session outputs, and learn agent architecture & prompting before adding shared contracts, API, DB, and web plumbing.

| Module ID | Responsibility | Depends on | Target Day |
|---|---|---|---|
| `voice-agent` | Minimal root `uv` workspace (`apps/agent` only), LiveKit Agents + Sarvam (`saaras:v4`, `sarvam-105b-conversations`, `bulbul:v4-flash`) 3-phase interviewer (`Intro → Technical → WrapUp`), static Resume + JD + sample memory fixture, `RecorderIO` mixed audio + timestamped session export, automated unit/turn tests + live `lk agent debugger` chat & `console` voice testing | — | Day 1 (Dec 25) |
| `backend-foundation` | `apps/api` (FastAPI + SQLAlchemy + Alembic + Redis ARQ), shared Pydantic contracts extracted from real Module 1 session outputs, Docker Compose (PostgreSQL, Redis, `fake-gcs-server`), GCS-compatible `ObjectStorage` helper, Better Auth JWKS verifier, internal agent hooks (`/internal/interviews/{id}/context` & `/complete`) | `voice-agent` | Day 2 (Dec 26) |
| `intake-planning` | Resume PDF upload to bucket + parsing (Sarvam Document AI Parse w/ `pypdf` fallback), JD intake, `sarvam-105b` dynamic interview plan generator reading active `user_memories` (replacing the static fixture) | `backend-foundation` | Day 2 (Dec 26) |
| `evaluation-memory` | Redis (ARQ) worker running `sarvam-105b` on timestamped transcripts to produce structured evaluation report (nudge/stuck counts, timestamps, ideal answers, rubric) + update `user_memories` for future retakes | `backend-foundation`, `voice-agent` | Day 3 (Dec 27) |
| `interview-room-ui` | `apps/web` (Next.js App Router + Tailwind v4 + HeroUI v3 + Zustand + Better Auth w/ `pg.Pool` & `jwt` plugin): auth, dashboard, Resume/JD setup, live LiveKit voice room (mic controls, live topic indicator, captions, end call) | `intake-planning`, `voice-agent` | Day 3–4 |
| `report-ui-deploy` | Report page (HTML5 audio player synced to clickable transcript & mistake timestamps, ideal answers, struggle counts, retake flow) + Dockerfiles & GCP deployment | `interview-room-ui`, `evaluation-memory` | Day 4–5 |

## Build Order

`voice-agent` → `backend-foundation` → `intake-planning` → `evaluation-memory` → `interview-room-ui` → `report-ui-deploy`

## Module Specs Index

- `voice-agent` → [SPEC-voice-agent.md](./SPEC-voice-agent.md) *(approved)*
- `backend-foundation` → `spec/SPEC-backend-foundation.md` *(upcoming)*
- `intake-planning` → `spec/SPEC-intake-planning.md` *(upcoming)*
- `evaluation-memory` → `spec/SPEC-evaluation-memory.md` *(upcoming)*
- `interview-room-ui` → `spec/SPEC-interview-room-ui.md` *(upcoming)*
- `report-ui-deploy` → `spec/SPEC-report-ui-deploy.md` *(upcoming)*

## Stretch Modules (Deferred Until Core V1 Ships)

- `dsa-code-editor` — Interactive coding round editor paired with the voice interviewer
- `bulbul-v4-pro-debrief` — Async expressive spoken coaching summary on the report page using `bulbul:v4-pro`
