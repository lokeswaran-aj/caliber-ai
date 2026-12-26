# Implementation Plan: Live Interview Room (Module 4)

Source spec: [spec/SPEC-live-interview-room.md](../spec/SPEC-live-interview-room.md)  
Previous module: Module 3 (`resume-jd-intake`) complete — all tasks finished and verified.  
Reviewed by: Claude Opus 5.6 (`xhigh`) across two passes — all critical findings (C1–C6, B1–B3), important improvements (I1–I11, I-A–I-C), and minor polish items (M1–M6) incorporated below.

## Overview

Wire Caliber AI's Module 3 `InterviewBrief` directly into the Module 1 LiveKit + Sarvam voice interviewer inside a blind, full-viewport Zoom-inspired browser interview room featuring AI disclosure & versioned recording consent, a pre-call mic/speaker check, per-attempt rooms with an idempotent agent ownership handshake (`ready` → `in_progress` only after candidate + agent connect), a 60-second mid-call reconnect grace window, local-only `.local_runs/` recording export (keeping GCS upload & AI evaluation in Module 5), and targeted migration-first GCP Terraform/deploy parity.

## Architecture Decisions

- **Per-Attempt Room Names & Deterministic Agent Ownership (`agent_job_id = "{job_id}:{nonce}"` — C1, C4, B1, B2, I-B):**
  - `POST /api/interviews/{id}/join` on `ready` checks versioned consent (`CURRENT_RECORDING_CONSENT_VERSION = "v1"`), mints a per-attempt `livekit_room_name = f"interview-{id}-{nonce}"` when null, **keeps `status = "ready"`**, and returns a `5 min` dispatch token.
  - `POST /api/interviews/{id}/end` on `ready` resets `livekit_room_name = None` under `FOR UPDATE` before deleting the old room, preventing cancel-vs-`/started` races and letting retries mint a brand-new room.
  - Both `/context` and `/started` validate `(room_name, job_id, nonce)`: same `job_id` + same `nonce` returns idempotent `200` (safe on lost network responses); same `job_id` + different `nonce` returns `409 AGENT_RESTARTED` (catches LiveKit mid-call crash restarts at `/context` OR `/started` → agent posts `/ended` and deletes the room); stale room or different `job_id` returns `409 NOT_OWNER` (agent calls `ctx.shutdown()` only — never deletes the room or posts `/ended`).
- **Pre-`/started` Build & Job-Level Started Guard (B3):** `apps/agent` builds `InterviewState`, `AgentSession` (`build_voice_session`), `tts.prewarm()`, and registers `ReconnectGraceController` handlers **before** `connect()` / `/started`. Once `/started` returns `200`, a job-level `started_confirmed` flag tracks ownership (independent of `ctx.primary_session`), checks immediate candidate presence, and wraps everything through `session.start(...)` so any post-`/started` failure still posts `/ended` and deletes the room.
- **Triple-Layer Blind Interview Isolation (C2):**
  1. UI never renders plan topics/questions/hints or live phase/topic indicators.
  2. `GET /api/interviews/{id}` omits `interview_plan_json`.
  3. `apps/agent` sets `session_host=False` on `session.start(...)` AND candidate tokens set `can_publish_data=False`, `can_publish_sources=["microphone"]`.
- **Explicit Agent Dispatch + Deployment Parity (C3):** `apps/agent` registers `@server.rtc_session(agent_name="caliber-interviewer")`. `ApiSettings` adds `livekit_agent_deployment` (empty in GCP prod; `local` in local `.env` paired with `lk agent dev --deployment local`).
- **Lock-Free Rejoin, `departure_timeout = grace + 30s`, & Early `/ended` (I1–I5, I10, M4):** Rejoin releases the DB row lock before calling `LiveKitAPI.room.list_rooms` (`503` on LiveKit errors; conditional `UPDATE` to `completed` only if room is gone). `departure_timeout` is `90s` (`60s` grace + `30s`). `ReconnectGraceController` starts the grace timer *before* `session.interrupt(force=True)`, wraps welcome-back `generate_reply` in `try/except`, pauses topic elapsed time while disconnected, enforces a hard `target_duration_min + 15m` cap, and `on_session_end` posts `/ended` **before** slow MP3 export. `DELETE` locks with `FOR UPDATE`.
- **AI Disclosure & Versioned Recording Consent (C6, M2):** `PreCallLobby` discloses the AI interviewer and recording and requires `CURRENT_RECORDING_CONSENT_VERSION = "v1"` consent persisted on `interviews`. `IntroAgent` discloses Caliber AI's AI interviewer role; `WrapUpAgent` closes cleanly without promising an immediate Module 5 report.
- **Full-Viewport Studio UI, Fresh-Refetch Branching & Safe Media Lifecycle (I7–I9, I11, I-A, I-C):** `/interviews/[id]/page.tsx` delegates layout chrome to the client shell so live calls occupy the full viewport. `<LiveKitRoom>` freezes `options` at Join and switches devices via `room.switchActiveDevice(...)`; uses `useVoiceAssistant()` and `useTranscriptions()`. On non-`DUPLICATE_IDENTITY` disconnect, the UI **always refetches `GET /api/interviews/{id}` fresh** before branching (so cached `ready` never misroutes normal endings), runs a dedicated 15s wrapping-up poller with idempotent `POST /end` fallback, and defines the 20s Retry button as `POST /end` → `POST /join`.
- **Targeted Migration-First GCP Rollout & Zero-Manual-Secret Terraform (C5, I6, M1, M3):** `infra/scripts/deploy.sh` runs targeted `terraform apply -var=deploy_services=true -target='google_cloud_run_v2_job.migrate_auth[0]' -target='google_cloud_run_v2_job.migrate_api[0]'` and executes both migration jobs *before* full `terraform apply` rolling out services (when `SKIP_MIGRATE != "true"`). Terraform auto-generates `internal_api_secret`, wires IAM + `depends_on` for `api` and `agent` VM, and `docs/deployment.md` documents the no-active-interviews pre-deploy check + ephemeral `/tmp/caliber_runs` until Module 5.

## Dependency Order & Task List (10 Bite-Sized Tasks)

See [tasks/todo.md](./todo.md) for detailed acceptance criteria, file lists, and verification commands.

### Phase 1: Backend Lifecycle, LiveKit Service & Endpoints (`apps/api`)
- [x] **Task 1:** Add `livekit-api` dep, extend `ApiSettings` (incl. `livekit_agent_deployment`) & `.env.example`, add `in_progress`/`completed` statuses + nullable room/`agent_job_id`/timing/recording-consent columns via Alembic, and extend `reap_stale_jobs` cron
- [x] **Task 2:** Build `LiveKitService` (`5 min` restricted tokens: `can_publish_data=False`, mic-only, `departure_timeout=grace+30`, `deployment`, `list_rooms`, `delete_room`) and hidden fail-closed `/internal/interviews/{id}/{context,started,ended}` endpoints implementing the full ownership table + tests
- [x] **Task 3:** Make `GET /api/interviews/{id}` blind, add `POST /join` (versioned consent + per-attempt room + keeps `ready` + lock-free rejoin) & `POST /end` (resets room on `ready` & closes `in_progress`), lock `DELETE` with `FOR UPDATE`, and add real-Postgres route + concurrency tests

### Checkpoint 1: Backend API Verified
- [x] `alembic upgrade head` & `alembic check` clean; all `caliber-api` tests and `ruff` checks pass

### Phase 2: Voice Agent Context Wiring, Security & 60s Reconnect Grace (`apps/agent`)
- [x] **Task 4:** Add `httpx` dep, extend `AgentSettings` (`env_ignore_empty=True`), add `InterviewState.interview_id` + topic timer pause/resume, build `InternalApiClient` (`/context`, `/started`, `/ended` with typed ownership errors) + mocked unit tests
- [x] **Task 5a:** Wire explicit `agent_name`, ownership-checked `/context`, pre-`/started` session/handler construction, `connect` → `wait_for_participant` → idempotent `/started` handshake with job-level started flag, `session_host=False`, `/ended` before MP3 export, AI disclosure & Module 4 wrap-up prompts, and standalone fixture fallback
- [x] **Task 5b:** Build `ReconnectGraceController` (registered pre-start, immediate candidate check post-`/started`, timer-first + `interrupt(force=True)`, safe welcome-back `try/except`, `ROOM_DELETED` fast shutdown, paused topic timer, max-call-duration cap) + comprehensive `test_reconnect.py`

### Checkpoint 2: Backend + Agent Integration Verified
- [x] All `caliber-shared`, `caliber-api`, and `caliber-agent` tests and `ruff` checks pass
- [x] Standalone `lk agent console` / `lk agent debugger` verified working via local fixture fallback

### Phase 3: Blind Pre-Call Check & Full-Viewport Zoom-Style Live Room UI (`apps/web`)
- [x] **Task 6:** Install `livekit-client` & `@livekit/components-react`, update `intake-api.ts` & `StatusChip`, build `useAudioDevices` hook (live mic meter + speaker chime + device pickers w/ `setSinkId` fallback), and build `PreCallLobby` (AI disclosure, versioned recording consent checkbox, fast Rejoin mode)
- [x] **Task 7a:** Build modular Zoom-style live call components (`CallStageCanvas` w/ `useVoiceAssistant`, `CaptionsDrawer` w/ `useTranscriptions`, `CallControlDock` w/ `switchActiveDevice`, `LiveInterviewStage` w/ frozen options + 20s `/end`→`/join` Retry + `DUPLICATE_IDENTITY`/fresh-refetch disconnect flow, `InterviewCompleteView`)
- [x] **Task 7b:** Update `/interviews/[id]/page.tsx` (title + full-viewport chrome control) & `interview-plan-client.tsx` state machine (with fresh-refetch branching & dedicated 15s wrapping-up poller + `/end` fallback), remove Module 4 placeholder on `/dashboard`, update `RecentInterviewsCard` & `/interviews/new` copy

### Checkpoint 3: Frontend Build & Local Live E2E Verified
- [x] `pnpm --filter web typecheck && pnpm --filter web lint && pnpm --filter web build` pass cleanly
- [x] Full-stack local browser voice interview verified live with `lk agent dev --deployment local`

### Phase 4: Zero-Downtime GCP Terraform/Deploy Parity & Docs Sync
- [x] **Task 8:** Wire `INTERNAL_API_SECRET`, `API_BASE_URL`, `LIVEKIT_*`, `LIVEKIT_AGENT_NAME`, `LIVEKIT_AGENT_DEPLOYMENT=""`, `RECONNECT_GRACE_SECONDS`, and `depends_on` in `infra/terraform/`; update `infra/scripts/deploy.sh` with targeted migration-first rollout; update `docs/deployment.md`, `docs/code-map.md`, `docs/architecture.md`, and `README.md`

### Checkpoint 4: Module 4 Complete & Production-Deploy Ready
- [x] Full regression sweep passes across `caliber-shared`, `caliber-api`, `caliber-agent`, `web`, `terraform validate`, and `bash -n infra/scripts/deploy.sh`
- [ ] Ready for user approval to deploy and smoke-test in GCP production

## Parallelization Notes

- **Sequential dependencies:** Task 1 → Task 2 → Task 3; Task 4 → Task 5a → Task 5b; Task 6 → Task 7a → Task 7b.
- **Parallelizable:** After Task 2–3 lock backend contracts, Phase 2 (`apps/agent`, Tasks 4–5b) and Phase 3 (`apps/web`, Tasks 6–7a) can proceed independently; Task 8 (Terraform/deploy) depends only on Task 1 & Task 5b (env contract finalized) and is independent of Phase 3 UI work.

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Double-click `/join`, lost `/started` response, stale job, or mid-call crash restart burns or kills interview | High | Per-attempt `livekit_room_name` reset on `ready` `/end`, plus `agent_job_id` (`job_id:nonce`) ownership table across `/context` & `/started` distinguishing idempotent retries (`200`), crash restarts (`409 AGENT_RESTARTED`), and stale jobs (`409 NOT_OWNER`). |
| Exception or disconnect between `/started` and `session.start()` strands row `in_progress` | High | Build session & register handlers before `/started`; check immediate candidate presence post-`/started`; track job-level `started_confirmed` flag so `except` & `on_session_end` always post `/ended` + delete room. |
| `lk.agent.session` broadcasts tool outputs (`advance_topic`) or `get_agent_info` leaks hints | High | Pass `session_host=False` to `session.start(...)` and set `can_publish_data=False` + `can_publish_sources=["microphone"]` in candidate JWT. |
| Local `lk agent dev` (CLI >= 2.19) registers random `dev-*` deployment and never receives jobs | High | Add `LIVEKIT_AGENT_DEPLOYMENT` setting (empty in prod, `local` in local `.env`) and run `lk agent dev --deployment local`. |
| Stale cached `ready` status in UI misroutes normal call endings to "Couldn't start" | High | Always refetch `GET /api/interviews/{id}` fresh on disconnect before branching; dedicated 15s wrapping-up poller calls idempotent `POST /end` if still `in_progress`. |
| `deploy.sh` rolls out code referencing new columns before Alembic runs | High | Run targeted `terraform apply` for `migrate_auth[0]` + `migrate_api[0]` and execute both jobs before full `terraform apply` (all new columns nullable). |
| Missing AI disclosure or voice recording consent (DPDP / policy) | High | Disclose AI interviewer in lobby + `IntroAgent` greeting; require & persist versioned consent (`CURRENT_RECORDING_CONSENT_VERSION = "v1"`) before `/join`; note Legal/Compliance gate before real external users. |
| Mid-call device switch recreates `<LiveKitRoom>` and drops the call | Med | Freeze `LiveKitRoom` `options` at Join and switch devices exclusively via `room.switchActiveDevice(...)`. |

## Open Questions

None — all specification and Opus 5.6 `xhigh` two-pass review items resolved.
