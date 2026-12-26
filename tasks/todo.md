# Tasks: Live Interview Room (Module 4)

> Linked plan: [tasks/plan.md](./plan.md) | Source spec: [spec/SPEC-live-interview-room.md](../spec/SPEC-live-interview-room.md)
> **Rule:** Implement **one task at a time**, test thoroughly, let the user review, and commit only after explicit user go-ahead.

---

## Task 1: Extend Interview Schema, API Config & Stale-Session Sweeper (`apps/api`)

**Description:** Install `livekit-api` in `apps/api` via `uv add --package caliber-api livekit-api` and document `INTERNAL_API_SECRET`, `API_BASE_URL`, `LIVEKIT_AGENT_NAME`, `LIVEKIT_AGENT_DEPLOYMENT`, and `RECONNECT_GRACE_SECONDS` in `.env.example`. Extend `ApiSettings` in `apps/api/src/caliber_api/config.py` with `livekit_url`, `livekit_api_key`, `livekit_api_secret`, `livekit_agent_name` (`"caliber-interviewer"`), `livekit_agent_deployment` (`""`), `internal_api_secret`, and `reconnect_grace_seconds` (`60`). Add `IN_PROGRESS = "in_progress"` and `COMPLETED = "completed"` to `InterviewStatus`, add nullable `livekit_room_name` (`String(128)`, unique), `agent_job_id` (`String(128)`), `started_at`, `ended_at`, `recording_consent_accepted_at` (`DateTime(timezone=True)`), and `recording_consent_version` (`String(32)`) to `Interview`, generate & apply one Alembic migration, and extend `reap_stale_jobs` in `apps/api/src/caliber_api/worker/reaper.py` to sweep `in_progress` interviews older than 2 hours to `completed` (updating the exact-match reaper assertion in `apps/api/tests/test_worker.py`).

**Acceptance criteria:**
- [x] `uv sync --all-packages` resolves `livekit-api` cleanly with no hand-pinned versions.
- [x] `alembic upgrade head` and `alembic check` succeed cleanly with zero schema drift, all 6 new columns nullable, and Better Auth tables untouched.
- [x] Real-Postgres tests verify `livekit_room_name` uniqueness, `agent_job_id` / timing / recording-consent persistence, and `reap_stale_jobs` sweeping stale `in_progress` interviews (>2h) to `completed` without touching fresh `in_progress` rows.

**Verification:**
- [x] `uv run --package caliber-api alembic -c apps/api/alembic.ini upgrade head && uv run --package caliber-api alembic -c apps/api/alembic.ini check`
- [x] `uv run --package caliber-api pytest apps/api/tests/test_models.py apps/api/tests/test_worker.py apps/api/tests/test_alembic.py -v`
- [x] `uv run ruff check apps/api && uv run ruff format --check apps/api`

**Dependencies:** None

**Files likely touched:**
- `.env.example`
- `apps/api/pyproject.toml`
- `uv.lock`
- `apps/api/src/caliber_api/config.py`
- `apps/api/src/caliber_api/models/enums.py`
- `apps/api/src/caliber_api/models/interview.py`
- `apps/api/alembic/versions/<rev>_add_interview_room_fields.py`
- `apps/api/src/caliber_api/worker/reaper.py`
- `apps/api/tests/test_models.py`
- `apps/api/tests/test_worker.py`

**Estimated scope:** Medium

---

## Task 2: Build `LiveKitService` & Hidden Internal Agent Endpoints with Ownership Table (`apps/api`)

**Description:** Create `apps/api/src/caliber_api/services/livekit_service.py` providing `LiveKitService` (configured from `ApiSettings`, raising `APIError(503, LIVEKIT_NOT_CONFIGURED)` if LiveKit credentials are missing):
- `mint_interview_token(...)`: issues a **5-minute** `AccessToken` (`identity=user_id`, `name=user_name`, `VideoGrants(room_join=True, room=room_name, can_publish=True, can_subscribe=True, can_publish_data=False, can_publish_sources=["microphone"])`). When `agent_name` and `interview_id` are passed (ready join), attaches `RoomConfiguration(empty_timeout=120, departure_timeout=reconnect_grace_seconds + 30, max_participants=2, agents=[RoomAgentDispatch(agent_name=..., deployment=..., metadata=JSON)])`; omits `RoomConfiguration` on rejoin.
- `is_room_active(room_name)`: queries `LiveKitAPI.room.list_rooms(ListRoomsRequest(names=[room_name]))` with bounded timeout, raising `LiveKitUnavailableError` (`503`) on transport/API errors.
- `delete_room(room_name)`: calls `LiveKitAPI.room.delete_room(DeleteRoomRequest(room=room_name))`, ignoring `NOT_FOUND` cleanly.

Create `apps/api/src/caliber_api/routes/internal_interviews.py` mounted in `main.py` with `include_in_schema=False`:
- Fail-closed `verify_internal_secret` dependency (`503` if `INTERNAL_API_SECRET` unset; UTF-8 byte comparison via `hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))`, `401` on mismatch).
- Implement the deterministic **Ownership Table** (`agent_job_id = "{job_id}:{nonce}"`) identically across `GET /internal/interviews/{interview_id}/context` (`?room_name=...&job_id=...&nonce=...`) and `POST /internal/interviews/{interview_id}/started` (`{ room_name, job_id, nonce }`):
  - `livekit_room_name != room_name` → `409 NOT_OWNER`
  - `status == "ready"` (plan present) → `/context` returns `200` with validated `InterviewBrief`; `/started` atomically transitions `ready` → `in_progress`, sets `started_at` and `agent_job_id`, returns `200`
  - `status == "in_progress"` & same `job_id` + same `nonce` → idempotent `200` (safe on lost response retry)
  - `status == "in_progress"` & same `job_id` + different `nonce` → `409 AGENT_RESTARTED`
  - `status == "in_progress"` & different `job_id` → `409 NOT_OWNER`
  - `status == "completed"` → `409 INTERVIEW_ALREADY_COMPLETED`
- `POST /internal/interviews/{interview_id}/ended` (`{ reason, room_name?, duration_sec?, final_phase? }`): conditional `UPDATE ... SET status='completed', ended_at=:now WHERE id=:id AND status='in_progress' AND (:room_name IS NULL OR livekit_room_name = :room_name)`; idempotent `200 OK` if already `completed`; `404` if missing.

**Acceptance criteria:**
- [x] Unit tests verify `5 min` TTL, `can_publish_data=False`, `can_publish_sources=["microphone"]`, `departure_timeout=grace+30`, `deployment` forwarding, dispatch omitted on rejoin, `is_room_active` (`True`/`False`/`503`), and idempotent `delete_room`.
- [x] Real-Postgres route tests verify `/internal/*` omitted from OpenAPI schema, fail-closed `503`, non-ASCII-safe `401`, full ownership table (including lost-response retry idempotent `200`, same-job new-nonce `409 AGENT_RESTARTED`, stale room / different job `409 NOT_OWNER`), and `/ended` room-name matching.
- [x] FastAPI boots cleanly when `LIVEKIT_*` or `INTERNAL_API_SECRET` are unset.

**Verification:**
- [x] `uv run --package caliber-api pytest apps/api/tests/test_livekit_service.py apps/api/tests/test_internal_interviews.py -v`
- [x] `uv run ruff check apps/api && uv run ruff format --check apps/api`

**Dependencies:** Task 1

**Files likely touched:**
- `apps/api/src/caliber_api/services/livekit_service.py`
- `apps/api/src/caliber_api/routes/internal_interviews.py`
- `apps/api/src/caliber_api/main.py`
- `apps/api/tests/test_livekit_service.py`
- `apps/api/tests/test_internal_interviews.py`

**Estimated scope:** Medium (5 files)

---

## Task 3: Blind GET, Per-Attempt `/join`, Safe `/end`, and Locked `DELETE` (`apps/api`)

**Description:** Update `apps/api/src/caliber_api/routes/interviews.py` to enforce blind interviews, versioned recording consent (`CURRENT_RECORDING_CONSENT_VERSION = "v1"`), per-attempt rooms, and safe lifecycle transitions:
- Remove `interview_plan_json` from `GET /api/interviews/{id}` (add `started_at`, `ended_at`, `recording_consent_accepted_at`, `recording_consent_version` to response DTO).
- Add `POST /api/interviews/{id}/join` (accepting `{ recording_consent_accepted?: bool }`):
  - Lock owned row (`SELECT ... FOR UPDATE`) for the brief DB check only. Reject `completed` (`409 INTERVIEW_ALREADY_COMPLETED`) and `queued`/`generating_plan`/`failed`/null plan (`409 INTERVIEW_NOT_READY`).
  - **On `ready`:** verify `recording_consent_accepted_at is not None and recording_consent_version == CURRENT_RECORDING_CONSENT_VERSION` or `payload.recording_consent_accepted is True` (`422 RECORDING_CONSENT_REQUIRED` otherwise), persist consent, mint `livekit_room_name = f"interview-{id}-{uuid4().hex[:8]}"` when null, **keep `status = "ready"`**, commit & release lock, and return `5 min` dispatch token (`is_rejoin=False`).
  - **On `in_progress` (rejoin):** capture `room_name`, **commit/release DB lock BEFORE calling `livekit_service.is_room_active(room_name)`**. On LiveKit error return `503`; if room alive return `5 min` rejoin token (`is_rejoin=True`, no dispatch); if room gone run conditional `UPDATE ... SET status='completed', ended_at=:now WHERE id=:id AND status='in_progress' AND livekit_room_name=:room_name`, commit, and return `409 INTERVIEW_ALREADY_COMPLETED`.
- Add `POST /api/interviews/{id}/end`: lock owned row; on `ready` capture `old_room`, **reset `livekit_room_name = None`**, commit & release lock, best-effort `delete_room(old_room)` (row stays `ready`); on `in_progress` mark `completed` + `ended_at`, commit & release lock, then best-effort `delete_room`; idempotent `200 OK` on `completed`; `409` on other statuses.
- Lock `DELETE /api/interviews/{id}` with `SELECT ... FOR UPDATE` and reject `in_progress` with `409 INTERVIEW_IN_PROGRESS`.
- Update existing `interview_plan_json` assertion in `apps/api/tests/test_interview_routes.py` and add real-Postgres tests covering concurrent double-`/join`, versioned consent mismatch, and `/end` on `ready` racing `/started`.

**Acceptance criteria:**
- [x] `GET /api/interviews/{id}` omits `interview_plan_json`.
- [x] Real-Postgres tests verify versioned recording consent (`422` when missing or outdated version → `200`), concurrent double-`/join` staying `ready` with same room name, `/end` on `ready` resetting `livekit_room_name` so a racing `/started` gets `409 NOT_OWNER`, rejoin with alive room (`is_rejoin=True`), LiveKit `503` never closing the row, expired room closing conditionally (`409`), idempotent `/end` on `completed`, and `DELETE` `FOR UPDATE` guard.

**Verification:**
- [x] `uv run --package caliber-api pytest apps/api/tests/test_interview_routes.py -v`
- [x] `uv run --package caliber-api pytest apps/api/tests -v`
- [x] `uv run ruff check apps/api && uv run ruff format --check apps/api`

**Dependencies:** Task 2

**Files likely touched:**
- `apps/api/src/caliber_api/routes/interviews.py`
- `apps/api/tests/test_interview_routes.py`

**Estimated scope:** Medium (2 files, concurrency & real-Postgres test suite)

---

## Checkpoint 1: Backend LiveKit & Lifecycle API Verified
- [x] `alembic upgrade head && alembic check` pass with zero drift
- [x] Full `apps/api` pytest suite and `ruff check` / `ruff format --check` pass
- [x] Review with human before proceeding to Phase 2

---

## Task 4: Agent Internal API Client, Settings & Topic Timer Pause (`apps/agent`)

**Description:** Add `httpx` to `apps/agent` via `uv add --package caliber-agent httpx`. Extend `AgentSettings` (`apps/agent/src/caliber_agent/config.py`) with `env_ignore_empty=True` and fields `api_base_url: str = ""`, `internal_api_secret: str = ""`, `livekit_agent_name: str = "caliber-interviewer"`, and `reconnect_grace_seconds: int = 60`. Extend `InterviewState` (`state.py`) with optional `interview_id: str | None = None` and `pause_topic_timer()` / `resume_topic_timer()` methods so disconnect grace time does not eat into a candidate's topic budget. Create `apps/agent/src/caliber_agent/api_client.py` implementing `InternalApiClient` with typed ownership errors (`AgentRestartedError`, `NotOwnerError`, `InterviewAlreadyCompletedError`, `InternalApiError`):
- `fetch_interview_context(interview_id, *, room_name, job_id, nonce)` → `GET /internal/interviews/{id}/context` (`10s` timeout, up to 2 retries on transient 5xx/network errors, validates `InterviewBrief`, maps `409 AGENT_RESTARTED` / `NOT_OWNER` / `INTERVIEW_ALREADY_COMPLETED` distinctly).
- `mark_interview_started(interview_id, *, room_name, job_id, nonce)` → `POST /internal/interviews/{id}/started` (`10s` timeout, up to 2 retries on transient 5xx/network errors; idempotent `200` on same `(job_id, nonce)`, maps `409 AGENT_RESTARTED` / `NOT_OWNER` / `INTERVIEW_ALREADY_COMPLETED` distinctly).
- `notify_interview_ended(interview_id, *, reason, room_name=None, duration_sec=None, final_phase=None)` → best-effort `POST /internal/interviews/{id}/ended` (bounded timeout + retry, logs errors without raising).

**Acceptance criteria:**
- [x] Empty `RECONNECT_GRACE_SECONDS=` in `.env` falls back to `60` without crashing `AgentSettings`.
- [x] `InterviewState` excludes paused disconnect intervals from `topic_elapsed_seconds` / `is_over_topic_budget`.
- [x] Mocked `httpx.MockTransport` tests verify auth headers, `/context` validation & retries, lost `/started` response followed by idempotent `200` retry, `409 AGENT_RESTARTED` vs `409 NOT_OWNER` mapping, and best-effort `/ended`.

**Verification:**
- [x] `uv run --package caliber-agent pytest apps/agent/tests/test_api_client.py apps/agent/tests/test_state.py -v`
- [x] `uv run ruff check apps/agent && uv run ruff format --check apps/agent`

**Dependencies:** Task 2 (internal API contract)

**Files likely touched:**
- `apps/agent/pyproject.toml`
- `uv.lock`
- `apps/agent/src/caliber_agent/config.py`
- `apps/agent/src/caliber_agent/state.py`
- `apps/agent/src/caliber_agent/api_client.py`
- `apps/agent/tests/test_api_client.py`
- `apps/agent/tests/test_state.py`

**Estimated scope:** Medium (6 files + `uv.lock`)

---

## Task 5a: Explicit Dispatch, Pre-`/started` Build, Ownership Handling, `session_host=False`, Early `/ended` & AI Disclosure (`apps/agent`)

**Description:** Wire `apps/agent/src/caliber_agent/server.py`, `prompts.py`, and `agents.py` for live web interviews while preserving standalone `lk agent console` / `debugger` fixture fallback:
- Register `@server.rtc_session(agent_name=get_settings().livekit_agent_name, on_session_end=on_session_end)`.
- Maintain a job-level `WebJobTracker(interview_id, room_name, started_confirmed, ended_notified)` so post-`/started` failure cleanup and `on_session_end` never rely on `ctx.primary_session`.
- Web interview startup sequence (`interview_id` in `ctx.job.metadata`, with fresh `process_nonce = uuid4().hex[:12]`):
  1. `fetch_interview_context(interview_id, room_name=..., job_id=..., nonce=...)`: `AgentRestartedError` → post `/ended` + `await ctx.delete_room()` + `shutdown()`; `NotOwnerError` / `InterviewAlreadyCompletedError` → `shutdown()` ONLY; other error → `await ctx.delete_room()` + `shutdown()` (row stays `ready`).
  2. Build `InterviewState`, `AgentSession` (`build_voice_session`), `tts.prewarm()`, and register `@session.on("close")` **BEFORE `connect()` and `/started`** (any config/build error deletes room & leaves row `ready`).
  3. `await ctx.connect()` and `await asyncio.wait_for(ctx.wait_for_participant(identity=candidate_user_id), timeout=45)` (timeout/error → `await ctx.delete_room()` + `shutdown()`, row stays `ready`).
  4. `mark_interview_started(interview_id, room_name=..., job_id=..., nonce=...)`: `200` → `tracker.started_confirmed = True`; `AgentRestartedError` → post `/ended` + `delete_room()` + `shutdown()`; `NotOwnerError` / `InterviewAlreadyCompletedError` → `shutdown()` ONLY; non-409 error → `delete_room()` + `shutdown()`.
  5. Wrap everything after `started_confirmed = True` in `try ... except BaseException:` so any exception before/during `session.start` closes recorder, posts `/ended`, and deletes room.
  6. Call `session.start(..., session_host=False, room_options=RoomOptions(close_on_disconnect=False, delete_room_on_close=True, participant_identity=candidate_user_id, text_input=False), record=False)`.
- In `on_session_end`: check `WebJobTracker` first and call `notify_interview_ended(...)` **BEFORE** running local `asyncio.to_thread(export_session_recording, ...)` (keeping local `.local_runs/` export intact when `primary_session` exists).
- Update `prompts.py` & `agents.py`: explicitly disclose Caliber AI's **AI technical interviewer** role in Intro, and update WrapUp closing copy so it does not falsely promise an immediate Module 5 feedback report.

**Acceptance criteria:**
- [x] Unit tests verify ownership error actions (stale job `NOT_OWNER` never deletes room or posts `/ended`; `kill -9` restart `AGENT_RESTARTED` on `/context` posts `/ended` + deletes room; exception between `/started` and `session.start` posts `/ended` + deletes room; `session_host=False` in web mode; `/ended` posted before `export_session_recording`).
- [x] Existing `test_workflow.py` (offline) and `test_recording.py` tests pass.

**Verification:**
- [x] `uv run --package caliber-agent pytest apps/agent/tests -m "not live" -v`
- [x] `uv run ruff check apps/agent && uv run ruff format --check apps/agent`

**Dependencies:** Task 4

**Files likely touched:**
- `apps/agent/src/caliber_agent/prompts.py`
- `apps/agent/src/caliber_agent/agents.py`
- `apps/agent/src/caliber_agent/server.py`
- `apps/agent/tests/test_workflow.py`

**Estimated scope:** Medium (4 files)

---

## Task 5b: `ReconnectGraceController` (Pre-Start Handlers, 60s Grace, `ROOM_DELETED` & Max Call Cap) (`apps/agent`)

**Description:** Implement `apps/agent/src/caliber_agent/reconnect.py` and wire it in `server.py` **registered BEFORE `connect()` / `/started`**, activated immediately after `started_confirmed = True`:
- Post-`/started` immediate presence check: if `ctx.room` already disconnected, trigger shutdown immediately; if `candidate_user_id` is absent from `ctx.room.remote_participants`, immediately start the `60s` grace timer.
- On candidate `participant_disconnected` (when active & not `closing`):
  - On `rtc.DisconnectReason.ROOM_DELETED`: mark `closing = True`, cancel timers, call `session.shutdown(drain=False)` immediately.
  - Otherwise: pause topic timer (`state.pause_topic_timer()`), **start the `reconnect_grace_seconds` (`60s`) asyncio timer FIRST**, then call `session.interrupt(force=True)` inside `try / except Exception`.
- On candidate `participant_connected` (when active, not `closing`, grace timer pending):
  - Cancel grace timer, call `state.resume_topic_timer()`, and trigger warm welcome-back `session.generate_reply(...)` wrapped in `try / except Exception` (safe if goodbye is draining).
- On `ctx.room.on("disconnected")` or `@session.on("close")`: mark `closing = True`, cancel grace & max-duration timers, ensure `session.shutdown(drain=False)`.
- Max-call-duration guard: schedule `(brief.target_duration_min + 15) * 60`s asyncio task shutting down cleanly if exceeded.
- Write comprehensive tests in `apps/agent/tests/test_reconnect.py` covering all Task 5a + 5b edge cases (lost `/started` retry, stale job `NOT_OWNER`, `kill -9` restart `AGENT_RESTARTED`, exception between `/started` and `session.start`, immediate missing candidate, timer-first + `interrupt(force=True)` raising, welcome-back `try/except`, `ROOM_DELETED`, paused topic timer, max-call cap).

**Acceptance criteria:**
- [x] All edge-case tests in `test_reconnect.py` pass deterministically without real network calls.
- [x] Standalone `lk agent console apps/agent/src/caliber_agent/server.py` (or `lk agent debugger`) starts cleanly and uses local fixture fallback.

**Verification:**
- [x] `uv run --package caliber-agent pytest apps/agent/tests -m "not live" -v`
- [x] `uv run ruff check apps/agent && uv run ruff format --check apps/agent`
- [x] Manual check: run `lk agent debugger start apps/agent/src/caliber_agent/server.py` (or `lk agent console`) and verify local fixture fallback works

**Dependencies:** Task 5a

**Files likely touched:**
- `apps/agent/src/caliber_agent/reconnect.py`
- `apps/agent/src/caliber_agent/server.py`
- `apps/agent/tests/test_reconnect.py`

**Estimated scope:** Small–Medium (3 files)

---

## Checkpoint 2: Backend + Agent Integration Verified
- [x] All `caliber-shared`, `caliber-api`, and `caliber-agent` tests pass
- [x] `ruff check` and `ruff format --check` pass across all 3 Python packages
- [x] Standalone `lk agent console` / `debugger` verified working
- [x] Review with human before proceeding to Phase 3

---

## Task 6: Frontend LiveKit Setup, Audio Device Hook & Blind Pre-Call Lobby (`apps/web`)

**Description:** Install `livekit-client` and `@livekit/components-react` via `pnpm --filter web add livekit-client @livekit/components-react`. Update `apps/web/src/lib/intake-api.ts` (remove `interview_plan_json` from `InterviewDetail`, add `started_at`, `ended_at`, `recording_consent_accepted_at`, `recording_consent_version`, `JoinInterviewResponse`, `joinInterview(id, { recording_consent_accepted })`, `endInterview(id)`). Update `StatusChip` for `in_progress` (*In Progress*, `accent`) and `completed` (*Completed*, `success`). Create:
- `apps/web/src/hooks/use-audio-devices.ts`: requests mic permission, enumerates `audioinput` & `audiooutput` devices (`devicechange` listener), drives live mic level (`0..1`) via Web Audio `AnalyserNode` with guaranteed `stopPreview()` track cleanup, and plays a synthesized Web Audio speaker chime via `setSinkId` when supported (`supportsOutputSelection` fallback for Safari/Firefox).
- `apps/web/src/components/interview-room/pre-call-lobby.tsx`: Zoom/studio green room using HeroUI v3 + Tailwind v4 semantic tokens:
  - **Ready mode:** role, company, target duration, **AI Interviewer & Voice Recording Disclosure** + required consent checkbox (pre-checked only if `recording_consent_version === "v1"` already recorded), live mic level bar with permission recovery guidance, mic & speaker dropdowns, **Test Speaker** button, and **Join Interview** CTA (saving chosen device IDs in `sessionStorage` and stopping preview stream before join).
  - **Fast Rejoin mode (`in_progress`):** streamlined one-click **Rejoin Interview** card using saved `sessionStorage` devices (skipping mandatory mic check so the `60s` grace window isn't wasted, with optional expandable device picker).

**Acceptance criteria:**
- [x] Live mic meter reacts in real time and stops all `MediaStream` tracks cleanly on unmount or Join.
- [x] **Join Interview** is disabled until recording consent is checked; **Rejoin Interview** works in one click.
- [x] Zero plan spoilers exist in `PreCallLobby` or `intake-api.ts`.
- [x] `pnpm --filter web typecheck && pnpm --filter web lint` pass with zero errors.

**Verification:**
- [x] `pnpm --filter web typecheck && pnpm --filter web lint`

**Dependencies:** Task 3

**Files likely touched:**
- `apps/web/package.json`
- `pnpm-lock.yaml`
- `apps/web/src/lib/intake-api.ts`
- `apps/web/src/components/intake/status-chip.tsx`
- `apps/web/src/hooks/use-audio-devices.ts`
- `apps/web/src/components/interview-room/pre-call-lobby.tsx`

**Estimated scope:** Medium (5 source files + lockfile)

---

## Task 7a: Modular Full-Viewport Zoom-Style Live Room Components (`apps/web`)

**Description:** Build focused, composable live voice room components under `apps/web/src/components/interview-room/` (each <200 lines, HeroUI v3 + Tailwind v4 semantic tokens only, WCAG 2.1 AA keyboard/ARIA, responsive `320px–1440px`, **zero phase/topic indicators**):
- `call-stage-canvas.tsx`: minimal top header (role/company, live connection pill, monospace `MM:SS` timer) + two-tile Zoom-style voice stage using **`useVoiceAssistant()`** (NOT `useAgent`) for the Interviewer audio visualizer tile (`Connecting interviewer…` / `Listening` / `Thinking` / `Speaking`) and a compact Candidate mic activity/muted tile.
- `captions-drawer.tsx`: toggleable `CC` panel (OFF by default) using `useTranscriptions()` (`lk.transcription`), merging interim/final updates by `lk.segment_id` with *Interviewer* / *You* labels.
- `call-control-dock.tsx`: floating Zoom-style control bar with Mute/Unmute (`aria-pressed`, `M` shortcut ignored in inputs), mid-call Audio Device Switcher popover (`room.switchActiveDevice` only — never mutating `<LiveKitRoom>` options), `CC` toggle, and confirmed HeroUI `AlertDialog` **End Interview**.
- `live-interview-stage.tsx`: `<LiveKitRoom>` with **frozen `options` memoized at Join** + `<RoomAudioRenderer />`, autoplay unlock bar (`room.startAudio()`), 20s agent-join timeout warning with explicit **Retry** (`POST /end` → `POST /join` minting a fresh per-attempt room & dispatch) and **Cancel** (`POST /end` returning to `PreCallLobby` while keeping `ready` intact), and disconnect reporting passing the `DisconnectReason` up to the parent shell (distinguishing `DUPLICATE_IDENTITY`, `ROOM_DELETED`, and unexpected drops).
- `interview-complete-view.tsx`: post-call confirmation screen showing role, company, elapsed duration (`started_at` → `ended_at`), Module 5 report/audio placeholder note, and links to `/dashboard` & `/interviews/new`.

**Acceptance criteria:**
- [x] Uses `useVoiceAssistant()` (never `useAgent`) and freezes `<LiveKitRoom>` options so mid-call device switches never drop the connection.
- [x] 20s timeout **Retry** explicitly runs `POST /end` → `POST /join` so LiveKit dispatches to a brand-new room.
- [x] Zero phase/topic indicators or plan spoilers appear anywhere in live call components.
- [x] `pnpm --filter web typecheck && pnpm --filter web lint` pass with zero errors.

**Verification:**
- [x] `pnpm --filter web typecheck && pnpm --filter web lint`

**Dependencies:** Task 6

**Files likely touched:**
- `apps/web/src/components/interview-room/call-stage-canvas.tsx`
- `apps/web/src/components/interview-room/captions-drawer.tsx`
- `apps/web/src/components/interview-room/call-control-dock.tsx`
- `apps/web/src/components/interview-room/live-interview-stage.tsx`
- `apps/web/src/components/interview-room/interview-complete-view.tsx`

**Estimated scope:** Medium (5 files)

---

## Task 7b: Wire `/interviews/[id]` Full-Viewport Shell, Fresh-Refetch State Machine, Dashboard & Setup Copy (`apps/web`)

**Description:** Wire the complete blind lobby → full-viewport live room → completion flow across Next.js routes:
- Update `apps/web/src/app/interviews/[id]/page.tsx`: rename page title to `"Mock Interview — Caliber AI"` and pass `user` email/name into the client shell so non-call states render the standard header + `max-w-5xl` layout while active live calls render true full-viewport (`min-h-screen`) with no stray navigation links.
- Update `apps/web/src/app/interviews/[id]/interview-plan-client.tsx`: state machine covering `Preparing` (`queued`/`generating_plan`), `Failed` (+ Retry), `PreCallLobby` (`ready`), fast `Rejoin` (`in_progress`), full-viewport `LiveInterviewStage`, `DuplicateTabView` (`DUPLICATE_IDENTITY`), `StartFailedView` (fresh status still `ready`), dedicated `WrappingUp` poller, and `InterviewCompleteView` (`completed`):
  - On any non-`DUPLICATE_IDENTITY` room disconnect: **always refetch `GET /api/interviews/{id}` fresh** before branching (never rely on cached `ready`!).
  - If fresh status is `in_progress` after `ROOM_DELETED` or user End: run a dedicated `1s` wrapping-up poller (up to `15s`, independent of `usePollingResource`) until `completed`; if still `in_progress` after `15s`, call idempotent `POST /api/interviews/{id}/end` and transition to `InterviewCompleteView`.
  - If `/join` on Rejoin returns `409 INTERVIEW_ALREADY_COMPLETED`: immediately refetch and show `InterviewCompleteView`.
- Update `apps/web/src/app/dashboard/page.tsx`: remove `"Live Voice Interview Room — Coming in Module 4"` card.
- Update `apps/web/src/app/dashboard/recent-interviews-card.tsx`: update copy (*Recent Interviews*) and contextual action labels (`Start Interview`, `Rejoin`, `View Summary`, `View Status`).
- Update `apps/web/src/app/interviews/new/interview-setup-client.tsx`: update Step 3 CTA to `"Prepare Interview"`.

**Acceptance criteria:**
- [x] Live call renders full-viewport with zero stray header links; non-call states keep the normal header.
- [x] Normal call endings always refetch fresh status (never misrouting to "Couldn't start" due to cached `ready`), and 15s wrapping-up fallback calls idempotent `POST /end`.
- [x] `pnpm --filter web typecheck && pnpm --filter web lint && pnpm --filter web build` pass cleanly.

**Verification:**
- [x] `pnpm --filter web typecheck && pnpm --filter web lint && pnpm --filter web build`
- [x] Manual full-stack live E2E browser test (`lk agent dev --deployment local`): Demo Preset → Prepare Interview → blind lobby w/ AI disclosure + consent + mic/speaker check → Join → live Sarvam conversation + toggle `CC` captions → mid-call refresh + one-click Rejoin within 60s → End Interview → verify DB `completed` + `.local_runs/` export

**Dependencies:** Task 5b, Task 7a

**Files likely touched:**
- `apps/web/src/app/interviews/[id]/page.tsx`
- `apps/web/src/app/interviews/[id]/interview-plan-client.tsx`
- `apps/web/src/app/dashboard/page.tsx`
- `apps/web/src/app/dashboard/recent-interviews-card.tsx`
- `apps/web/src/app/interviews/new/interview-setup-client.tsx`

**Estimated scope:** Medium (5 files)

---

## Checkpoint 3: Frontend Build & Local Live E2E Verified
- [x] `pnpm --filter web typecheck && pnpm --filter web lint && pnpm --filter web build` pass
- [x] Full-stack local browser voice E2E verified (`lk agent dev --deployment local`) across Join, Captions, 60s Refresh Rejoin, and End Call
- [x] Responsive (`375px`, `1280px`) and keyboard/ARIA checks verified
- [x] Review with human before proceeding to Phase 4

---

## Task 8: Zero-Downtime GCP Terraform/Deploy Parity & Living Docs Sync

**Description:** Wire Module 4 secrets/env vars into `infra/terraform/`, implement targeted migration-first rollout in `infra/scripts/deploy.sh`, and sync all living docs:
- `infra/terraform/secrets.tf`: add `random_password.internal_api_secret` + `google_secret_manager_secret.internal_api_secret` + `google_secret_manager_secret_version.internal_api_secret`.
- `infra/terraform/iam.tf`: grant `roles/secretmanager.secretAccessor` to `api` for `livekit_url`, `livekit_api_key`, `livekit_api_secret`, `internal_api_secret`; grant `agent` access to `internal_api_secret`.
- `infra/terraform/cloud_run.tf`: mount `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `INTERNAL_API_SECRET`, `LIVEKIT_AGENT_NAME="caliber-interviewer"`, `LIVEKIT_AGENT_DEPLOYMENT=""`, `RECONNECT_GRACE_SECONDS="60"` on `api`, and add the new IAM members + `google_secret_manager_secret_version.internal_api_secret` to `depends_on`.
- `infra/terraform/agent_vm.tf` & `infra/terraform/templates/agent-cloud-init.yaml.tftpl`: fetch `INTERNAL_API_SECRET` into tmpfs `/run/caliber-agent.env`, write `API_BASE_URL = local.api_run_url`, `LIVEKIT_AGENT_NAME="caliber-interviewer"`, `RECONNECT_GRACE_SECONDS="60"`, and add `agent_internal_api_secret` IAM + secret version to `depends_on`.
- `infra/scripts/deploy.sh`: when `SKIP_MIGRATE != "true"`, first run `terraform -chdir="${TF_DIR}" apply -input=false -auto-approve "${TF_VARS[@]}" -var="deploy_services=true" -target='google_cloud_run_v2_job.migrate_auth[0]' -target='google_cloud_run_v2_job.migrate_api[0]'`, execute `migrate_auth` and `migrate_api` (`--wait`), and THEN run the full `terraform apply -var="deploy_services=true"`.
- Update `docs/deployment.md` (migration-first rollout, pre-deploy check ensuring no active `in_progress` interviews before VM replacement, ephemeral `/tmp/caliber_runs` until Module 5), `docs/architecture.md` (align line 24 to token-based room creation), `docs/code-map.md`, and `README.md` (`lk agent dev --deployment local`).

**Acceptance criteria:**
- [x] `terraform fmt -check -recursive infra/terraform` and `terraform -chdir=infra/terraform validate` pass cleanly.
- [x] `bash -n infra/scripts/deploy.sh` passes cleanly and executes targeted migration jobs before full app rollout (skipped when `SKIP_MIGRATE=true`).
- [x] `docs/deployment.md`, `docs/architecture.md`, `docs/code-map.md`, and `README.md` accurately reflect all Module 4 files, env vars, and operational notes.

**Verification:**
- [x] `terraform fmt -check -recursive infra/terraform && terraform -chdir=infra/terraform validate && bash -n infra/scripts/deploy.sh`
- [x] `uv run --package caliber-shared pytest packages/caliber-shared/tests -v && uv run --package caliber-api pytest apps/api/tests -v && uv run --package caliber-agent pytest apps/agent/tests -m "not live" -v`
- [x] `uv run ruff check packages/caliber-shared apps/api apps/agent && uv run ruff format --check packages/caliber-shared apps/api apps/agent`
- [x] `pnpm --filter web typecheck && pnpm --filter web lint && pnpm --filter web build`

**Dependencies:** Task 1, Task 5b (independent of Phase 3 UI work; docs synced at module end)

**Files likely touched:**
- `infra/terraform/secrets.tf`
- `infra/terraform/iam.tf`
- `infra/terraform/cloud_run.tf`
- `infra/terraform/agent_vm.tf`
- `infra/terraform/templates/agent-cloud-init.yaml.tftpl`
- `infra/scripts/deploy.sh`
- `docs/deployment.md`
- `docs/architecture.md`
- `docs/code-map.md`
- `README.md`

**Estimated scope:** Medium (execute in two clean steps: Terraform/deploy first, then docs sync)

---

## Checkpoint 4: Module 4 Complete & Production-Deploy Ready
- [ ] All 10 tasks (1–8, including 5a/5b & 7a/7b) reviewed, verified, and committed
- [x] Full regression sweep + `terraform validate` + `bash -n infra/scripts/deploy.sh` pass cleanly
- [ ] Ready for GCP deployment (`infra/scripts/deploy.sh`) and live production smoke test upon user go-ahead
