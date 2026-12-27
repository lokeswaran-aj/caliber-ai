# Spec: Recording & Report — V1

- **Module ID:** `recording-and-report` (from [capability-map.md](./capability-map.md))
- **Status:** Approved
- **Depends on:** Module 1 (`voice-agent`), Module 2 (`web-auth-foundation`), Module 3 (`resume-jd-intake`), Module 4 (`live-interview-room`)

## Objective

Complete the post-interview feedback loop so that when a live voice mock interview finishes:
1. **Call audio & transcript capture:** `apps/agent` uploads the downmixed mono `recording.mp3` to `apps/api` (`POST /internal/interviews/{id}/recording`, persisted in private GCS / `fake-gcs-server`) and posts the timestamp-synced transcript turns, topic boundary events, and session metadata to `POST /internal/interviews/{id}/complete`. Standalone `lk agent console` / `lk agent debugger` sessions continue exporting locally to `.local_runs/` unchanged.
2. **Short-session eligibility gate:** If the candidate ended early without completing the session or covering at least half of the interview (`>= 2` candidate technical turns AND (`wrap_up` reached OR `>= ceil(planned_topics / 2)` topics covered OR elapsed duration `>= 50%` of target duration)), skip LLM evaluation and mark the report `too_short` with a clear *"Session too short — no report generated"* explanation while still keeping recorded audio and transcript accessible.
3. **Calibrated `sarvam-105b` evaluation:** For eligible sessions, the existing Redis/ARQ worker runs `evaluate_interview_job` using `sarvam-105b` to produce honest, evidence-backed rubric scores (`overall_score`, `verdict`, `technical_depth`, `problem_solving`, `communication`, optional `system_design`), per-topic evaluations with `nudge_count`, `stuck_count`, grounded clickable evidence moments (timestamps resolved deterministically from `transcript_turns` by `turn_index`), concrete senior-level `ideal_answer`s, strengths, prioritized improvement gaps, and `next_round_focus` (ready for Module 6 `memory-retakes`).
4. **Post-call report & synced playback UX:** Ending a live interview routes directly to `/interviews/[id]/report`, showing a live polling progress state until evaluation finishes, then presenting the structured feedback report alongside a clickable timestamp-synced transcript and sticky bottom HTML5 audio player supporting HTTP `206 Partial Content` byte-range seeking through an authenticated Next.js route proxy. Dashboard history displays report status/score pills and links completed interviews straight to their report. Deleting an interview cleans up its stored audio object.

## Tech Stack

- **Shared (`packages/caliber-shared`):** Pydantic v2 report schemas (`InterviewReportDraft`, `InterviewReportData`, `TopicEvaluation`, `EvidenceMoment`, `RubricScores`) and byte-range download support on `ObjectStorage`.
- **Backend API & Worker (`apps/api`):** FastAPI, async SQLAlchemy 2.0, Alembic migration adding `transcript_turns`, `interview_events`, and `interview_reports`, ARQ worker job `evaluate_interview_job`, `sarvam-105b` via `SarvamExtractor`.
- **Voice Agent (`apps/agent`):** `httpx` multipart/raw audio upload + JSON completion post in `InternalApiClient` and `on_session_end`.
- **Web App (`apps/web`):** Next.js App Router, HeroUI v3, Tailwind CSS v4 semantic tokens, TanStack Query, authenticated Same-Origin audio proxy (`GET /api/interviews/[id]/audio`), sticky HTML5 `<audio>` player with `Range` seeking, and synced transcript viewer.

## Commands

```bash
# Database migration
uv run --package caliber-api alembic -c apps/api/alembic.ini upgrade head
uv run --package caliber-api alembic -c apps/api/alembic.ini check

# Automated tests & lint
uv run --package caliber-shared pytest packages/caliber-shared/tests -m "not emulator" -v
uv run --package caliber-api pytest apps/api/tests -v
uv run --package caliber-agent pytest apps/agent/tests -m "not live" -v
uv run ruff check packages/caliber-shared apps/api apps/agent
uv run ruff format --check packages/caliber-shared apps/api apps/agent
pnpm --filter web typecheck && pnpm --filter web lint && pnpm --filter web build
```

## Architecture & Interfaces

### 1. Database Tables (`apps/api` + Alembic)

New enum `ReportStatus`: `pending | generating | ready | too_short | failed`.

- **`transcript_turns`**: `id` (UUID PK), `interview_id` (FK -> `interviews.id` ON DELETE CASCADE), `turn_index` (int, unique with `interview_id`), `speaker` (`candidate` | `interviewer`), `content` (text), `start_offset_sec` (float), `end_offset_sec` (float), `topic_id` (nullable str), `interrupted` (bool), `created_at`.
- **`interview_events`**: `id` (UUID PK), `interview_id` (FK -> `interviews.id` ON DELETE CASCADE), `event_index` (int, unique with `interview_id`), `event_type` (str), `phase` (nullable str), `topic_id` (nullable str), `offset_sec` (float), `summary` (nullable str), `created_at`.
- **`interview_reports`**: `id` (UUID PK), `interview_id` (FK -> `interviews.id` ON DELETE CASCADE, UNIQUE), `status` (`ReportStatus`), `overall_score` (nullable int 0–100), `verdict` (nullable str), `total_nudges` (nullable int), `total_stuck` (nullable int), `duration_sec` (nullable float), `audio_object_key` (nullable str), `audio_content_type` (nullable str), `audio_size_bytes` (nullable int), `too_short_reason` (nullable text), `error_message` (nullable text), `report_json` (nullable JSONB), `created_at`, `updated_at`.

### 2. Internal Agent Endpoints (`X-Internal-Secret`, hidden from OpenAPI)

- **`POST /internal/interviews/{interview_id}/recording`**: Uploads `audio/mpeg` or `audio/ogg` recording bytes (capped at 50 MB) to `recordings/{user_id}/{interview_id}/recording.{ext}` in `ObjectStorage` and upserts audio metadata on `interview_reports`.
- **`POST /internal/interviews/{interview_id}/complete`**: Idempotently marks `interviews.status = "completed"`, persists `transcript_turns` and `interview_events`, runs `check_evaluation_eligibility`, and either sets `interview_reports.status = "too_short"` or sets `status = "pending"` and enqueues `evaluate_interview_job`.

### 3. Candidate Endpoints (`CurrentUserDep`, owner-scoped)

- **`GET /api/interviews/{interview_id}/report`**: Returns report metadata, `report_status`, `has_audio`, `report` (`InterviewReportData`), `turns`, and `events` once the interview is `completed` (preserves blind-interview invariant while `ready`/`in_progress`).
- **`POST /api/interviews/{interview_id}/report/retry`**: Re-enqueues `evaluate_interview_job` when `report_status == "failed"` and stored turns are eligible.
- **`GET /api/interviews/{interview_id}/audio`**: Streams private call audio from `ObjectStorage` with `Accept-Ranges: bytes` and HTTP `206 Partial Content` support for `Range` headers (`Cache-Control: private, no-store`).
- **`GET /api/interviews`** & **`GET /api/interviews/{interview_id}`**: Include lightweight report metadata (`report_status`, `overall_score`, `verdict`, `has_audio`) via left outer join on `interview_reports`.
- **`DELETE /api/interviews/{interview_id}`**: Deletes `audio_object_key` from `ObjectStorage` best-effort alongside cascading DB delete.

### 4. Web App (`apps/web`)

- **`GET /api/interviews/[id]/audio`** (`apps/web/src/app/api/interviews/[id]/audio/route.ts`): Same-origin authenticated proxy using Better Auth `auth.api.getToken()` forwarding `Range` headers to FastAPI so native `<audio>` seeking works with zero tokens in URLs.
- **`/interviews/[id]/report`**: Full report page with live polling for `pending`/`generating`, clear `too_short` and `failed` (with retry) states, overall verdict & rubric strip, strengths/gaps, per-topic accordions with nudge/stuck badges, clickable evidence timestamps, expandable ideal answers, clickable synced transcript panel, and sticky bottom audio bar.
- **Post-call routing & Dashboard history**: Ending a live call navigates to `/interviews/[id]/report`; completed dashboard items show report score/status chips and link straight to `/interviews/[id]/report`.

## Boundaries

- **Always:** Keep `apps/agent` free of direct DB and GCS access; resolve evidence timestamps deterministically from `transcript_turns`; keep audio private and owner-scoped; run full backend, agent, and web verification.
- **Never:** Leak `interview_plan_json` or transcript/report before `completed`; burn LLM tokens on sessions below the 50% eligibility threshold; expose JWTs in query parameters.

## Success Criteria

1. Ending a completed interview uploads `recording.mp3` + turns/events, triggers `evaluate_interview_job`, and renders the structured report + playable synced audio on `/interviews/[id]/report`.
2. Ending a short session (< 50% topics & duration) marks `too_short` without calling `sarvam-105b` and displays *"Session too short — no report generated"*.
3. Clicking any transcript turn or feedback evidence timestamp seeks the sticky audio player to that exact offset (`206 Partial Content`) and highlights the active turn during playback.
4. Deleting an interview deletes its DB rows and removes its `recording.mp3` from storage.
5. All shared, API, agent, and web tests, typecheck, lint, and build pass cleanly.

## Out of Scope (Deferred)

- Cross-interview mistake memory (`user_memories`) and Round 2 retakes → Module 6 (`memory-retakes`).
- Expressive spoken coaching debrief via `bulbul:v4-pro` → Stretch module (`bulbul-v4-pro-debrief`).
- Public/shareable report links, PDF export, and video recording → Post-V1.
