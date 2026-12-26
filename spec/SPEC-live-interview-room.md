# Spec: Live Interview Room — V1

- **Module ID:** `live-interview-room` (from [capability-map.md](./capability-map.md))
- **Status:** Approved — Revised after Opus 5.6 `xhigh` architecture review & re-check (2026-12-26)
- **Depends on:** Module 1 (`voice-agent`), Module 2 (`web-auth-foundation`), Module 3 (`resume-jd-intake`)

## Objective

Connect Caliber AI's tailored Module 3 `InterviewBrief` directly to the Module 1 LiveKit + Sarvam real-time voice interviewer inside a polished, Zoom-inspired browser interview room — turning `/interviews/[id]` into a realistic, blind mock technical interview experience.

When a signed-in candidate opens `/interviews/[id]`:
1. **No spoilers (blind interview):** The generated `InterviewBrief` (topics, opening questions, key concepts, nudge hints) is never shown in the UI, never returned by `GET /api/interviews/{id}`, and never broadcast over LiveKit data channels (`session_host=False`, `can_publish_data=False`, `can_publish_sources=["microphone"]`). Once ready, the candidate sees only high-level metadata (role, company, target duration) and a **Pre-Call Check**.
2. **AI disclosure, recording consent & pre-call device check:** Before joining, the lobby clearly discloses that the interviewer is an **AI interviewer** and that **voice audio and transcripts are recorded** for practice feedback, requiring explicit recording consent (versioned and persisted on the interview row) before clicking **Join Interview**. The candidate tests their microphone (real-time audio level meter + permission handling), tests their speaker (playable test chime), and chooses between available input/output devices (with graceful fallback when `setSinkId` is unsupported). Entering the lobby or failing to connect before the agent starts keeps the interview `ready`.
3. **One-shot live session with per-attempt rooms & idempotent agent ownership:** Clicking **Join Interview** mints a per-attempt room name (`interview-{id}-{nonce}`) and a short-lived (`5 min`) LiveKit token with explicit agent dispatch (`caliber-interviewer`, optional `LIVEKIT_AGENT_DEPLOYMENT` for local dev) while keeping `status = "ready"`. The interview transitions `ready` → `in_progress` **only once the agent connects, confirms the candidate joined, and atomically calls `POST /internal/interviews/{id}/started`** with `(room_name, job_id, process_nonce)` — eliminating double-click burns, offline-agent stranding, lost-response retry burns, stale-job interference, and mid-call crash restarts.
4. **Zoom-style live voice call & 60-second reconnect grace:** During the call, the full-viewport room shows an interviewer audio visualizer tile (`useVoiceAssistant`), candidate mic tile, connection pill, elapsed `MM:SS` timer, mute (`M`), mid-call device switcher (`switchActiveDevice`), toggleable live captions (`CC`, OFF by default via `useTranscriptions()`), and confirmed **End Interview** — with **zero phase/topic indicators**. If the candidate refreshes or drops mid-call, `apps/agent` holds the session for `RECONNECT_GRACE_SECONDS` (`60s`, pausing topic budget time) and lets them click one-tap **Rejoin Interview** (skipping the mic check). If 60s elapse, the agent shuts down cleanly and marks the interview `completed`.
5. **Clean Module 4 / Module 5 boundary & zero-downtime GCP deploy parity:** When the call finishes (via `WrapUpAgent.end_interview`, candidate **End Interview**, grace expiry, or max-duration cap), `apps/agent` posts `POST /internal/interviews/{id}/ended` **first** (before slow MP3 export) and keeps writing `recording.mp3` + `session_export.json` locally to `.local_runs/<session_id>/` (deferring GCS upload, `transcript_turns`, and AI evaluation to Module 5). GCP Terraform & `deploy.sh` run migrations before service rollouts so production deployment works cleanly end-to-end. Standalone `lk agent console` / `lk agent debugger` continues working unchanged via local fixture fallback.

## Tech Stack Additions

> **Dependency rule:** Always install via `uv add` / `pnpm add` (never hand-pin versions).

- **Backend API (`apps/api`):**
  - `livekit-api` — LiveKit Server SDK (`AccessToken`, `VideoGrants`, `RoomConfiguration`, `RoomAgentDispatch`, `LiveKitAPI` room listing & deletion).
- **Voice Agent (`apps/agent`):**
  - `httpx` — async HTTP client for `GET /internal/interviews/{id}/context`, `POST /internal/interviews/{id}/started`, and `POST /internal/interviews/{id}/ended` (bounded timeouts, explicit retries on transient 5xx/network faults).
- **Web App (`apps/web`):**
  - `livekit-client` — WebRTC room connection, `DisconnectReason` handling (`ROOM_DELETED`, `DUPLICATE_IDENTITY`), mid-call `room.switchActiveDevice`, and autoplay unlock (`room.startAudio`).
  - `@livekit/components-react` — `LiveKitRoom`, `RoomAudioRenderer`, `useVoiceAssistant` (compatible with `<LiveKitRoom>` — do **not** use `useAgent`, which requires a `SessionProvider`), `useTranscriptions` (`lk.transcription` text streams), `useLocalParticipant`, `useRoomContext`, `useConnectionState`, and `BarVisualizer`.
  - Styled exclusively with Caliber AI's existing **HeroUI v3** + **Tailwind CSS v4** semantic tokens (no `@livekit/components-styles` import).

## Commands

```bash
# 1. Install new dependencies (resolved by package managers)
uv add --package caliber-api livekit-api
uv add --package caliber-agent httpx
pnpm --filter web add livekit-client @livekit/components-react

# 2. Local infrastructure & database migrations
docker compose up -d --wait postgres redis fake-gcs-server
uv run --package caliber-api alembic -c apps/api/alembic.ini upgrade head
uv run --package caliber-api alembic -c apps/api/alembic.ini check

# 3. Run all 4 local processes for live E2E voice testing
# NOTE: Set LIVEKIT_AGENT_DEPLOYMENT=local in repo-root .env so local dispatch matches `lk agent dev --deployment local`
# (LiveKit CLI >= 2.19 otherwise assigns a random `dev-*` deployment name that won't receive default `production` dispatches).
uv run --package caliber-api fastapi dev apps/api/src/caliber_api/main.py
uv run --package caliber-api arq caliber_api.worker.WorkerSettings
lk agent dev --deployment local apps/agent/src/caliber_agent/server.py
pnpm --filter web dev

# 4. Standalone terminal voice testing (must keep working via local fixture fallback)
lk agent console apps/agent/src/caliber_agent/server.py

# 5. Automated tests, lint, typecheck, build & Terraform validate
uv run --package caliber-shared pytest packages/caliber-shared/tests -v
uv run --package caliber-api pytest apps/api/tests -v
uv run --package caliber-agent pytest apps/agent/tests -m "not live" -v
uv run ruff check packages/caliber-shared apps/api apps/agent
uv run ruff format --check packages/caliber-shared apps/api apps/agent
pnpm --filter web typecheck && pnpm --filter web lint && pnpm --filter web build
terraform fmt -check -recursive infra/terraform && terraform -chdir=infra/terraform validate && bash -n infra/scripts/deploy.sh
```

## Architecture & Interfaces

### 1. Data Model Changes (`apps/api` + Alembic)

Extend `InterviewStatus` (`apps/api/src/caliber_api/models/enums.py`):
- `queued` → `generating_plan` → `ready` → `in_progress` → `completed`
- `failed` (plan generation failed)

Extend `interviews` table (`apps/api/src/caliber_api/models/interview.py`) via one Alembic migration (all new columns nullable for zero-downtime migration ahead of app rollout):

| Column | Type | Notes |
|---|---|---|
| `livekit_room_name` | `String(128)` nullable, unique | Per-attempt room name `f"interview-{id}-{nonce}"`, set on `/join` when null; reset to `None` by `/end` while `ready` |
| `agent_job_id` | `String(128)` nullable | Stores `f"{job_id}:{process_nonce}"` of the winning agent owner on `/started` (distinguishes idempotent retries, LiveKit crash restarts, and stale jobs) |
| `started_at` | `TIMESTAMPTZ` nullable | Set atomically on `POST /internal/interviews/{id}/started` (`ready` → `in_progress`) |
| `ended_at` | `TIMESTAMPTZ` nullable | Set when transitioning `in_progress` → `completed` |
| `recording_consent_accepted_at` | `TIMESTAMPTZ` nullable | Recorded when candidate accepts AI disclosure & voice recording consent before Join |
| `recording_consent_version` | `String(32)` nullable | Consent notice version (compared against `CURRENT_RECORDING_CONSENT_VERSION = "v1"`) |

> Existing `reap_stale_jobs` cron in `apps/api/src/caliber_api/worker/reaper.py` is extended to also sweep any `in_progress` interview with `started_at < now() - 2 hours` → `completed` (`ended_at = now()`) as a crash safety net.

### 2. Backend API Contracts (`apps/api`)

#### Candidate-Facing Endpoints (Better Auth `EdDSA` JWT via `CurrentUserDep`, strict `user_id` ownership check)

- **`GET /api/interviews/{id}`** *(blind interview contract)*:
  - Returns safe metadata only: `id`, `resume_id`, `job_description_id`, `role_title`, `company_name`, `target_duration_min`, `status`, `error_message`, `started_at`, `ended_at`, `recording_consent_accepted_at`, `recording_consent_version`, `created_at`, `updated_at`.
  - **Omits `interview_plan_json`** (candidates never receive topics, opening questions, concepts, or nudge hints).
- **`POST /api/interviews/{id}/join`** (`application/json`: `{ recording_consent_accepted?: boolean }`):
  - Fails with `503 LIVEKIT_NOT_CONFIGURED` if LiveKit credentials are missing.
  - **Phase 1 (short DB transaction with `SELECT ... FOR UPDATE`):**
    - Load owned row (`404` otherwise).
    - Reject `completed` with `409 INTERVIEW_ALREADY_COMPLETED`; reject `queued`/`generating_plan`/`failed` or missing `interview_plan_json` with `409 INTERVIEW_NOT_READY`.
    - **If `status == "ready"`:**
      - Require current recording consent (`row.recording_consent_accepted_at is not None and row.recording_consent_version == CURRENT_RECORDING_CONSENT_VERSION`, OR `payload.recording_consent_accepted is True`; otherwise `422 RECORDING_CONSENT_REQUIRED`). Persist `recording_consent_accepted_at = utcnow()`, `recording_consent_version = CURRENT_RECORDING_CONSENT_VERSION` when newly accepted.
      - If `row.livekit_room_name is None`: mint a fresh per-attempt room name `f"interview-{row.id}-{uuid4().hex[:8]}"`. **Leave `row.status = "ready"`**. Commit & release row lock.
      - Mint a `5 min` LiveKit `AccessToken` (`identity=user.user_id`, `name=user.name`) with strict grants:
        - `VideoGrants(room_join=True, room=room_name, can_publish=True, can_subscribe=True, can_publish_data=False, can_publish_sources=["microphone"])`
        - `RoomConfiguration(empty_timeout=120, departure_timeout=settings.reconnect_grace_seconds + 30, max_participants=2, agents=[RoomAgentDispatch(agent_name=settings.livekit_agent_name, deployment=settings.livekit_agent_deployment or "", metadata=json.dumps({"interview_id": str(row.id), "candidate_user_id": user.user_id}))])`
      - Return `200 OK`: `{ server_url, participant_token, room_name, reconnect_grace_seconds, is_rejoin: false }`. *(Repeat calls while still `ready` reuse the current `livekit_room_name` and are safe/idempotent.)*
    - **If `status == "in_progress"` (rejoin):**
      - Capture `room_name = row.livekit_room_name` and **commit/release the DB lock BEFORE calling LiveKit** (never hold a DB lock across network I/O).
      - Query `livekit_service.is_room_active(room_name)` (`list_rooms` with bounded timeout).
        - On LiveKit transport/API error: return `503 LIVEKIT_UNAVAILABLE` (never mark `completed` on transient LiveKit errors).
        - If room is **still alive**: mint a fresh `5 min` rejoin `AccessToken` for `room_name` with the same restricted grants (`can_publish_data=False`, `can_publish_sources=["microphone"]`) and **no `RoomConfiguration` dispatch**, returning `200 OK`: `{ server_url, participant_token, room_name, reconnect_grace_seconds, is_rejoin: true }`.
        - If room is **gone**: execute conditional `UPDATE interviews SET status = 'completed', ended_at = :now, updated_at = :now WHERE id = :id AND status = 'in_progress' AND livekit_room_name = :room_name`, commit, and return `409 INTERVIEW_ALREADY_COMPLETED`.
- **`POST /api/interviews/{id}/end`**:
  - Locks owned row (`SELECT ... FOR UPDATE`), releases lock before calling LiveKit `delete_room`:
    - If `status == "ready"` (candidate cancelled while connecting or triggered 20s Retry): capture `old_room = row.livekit_room_name`, **reset `row.livekit_room_name = None`**, keep `row.status = "ready"`, commit & release lock, best-effort `delete_room(old_room)` if present, and return `200 OK` with current interview DTO. *(Resetting `livekit_room_name` closes the cancel-vs-`/started` race and guarantees the next `/join` mints a brand-new room & dispatch!)*
    - If `status == "in_progress"`: set `status = "completed"`, `ended_at = utcnow()`, commit & release lock, then best-effort `delete_room(room_name)` (ignoring `NOT_FOUND`), return `200 OK` with updated interview DTO.
    - If `status == "completed"`: idempotent `200 OK`.
    - Otherwise (`queued`/`generating_plan`/`failed`): `409 INVALID_INTERVIEW_STATE`.
- **`DELETE /api/interviews/{id}`**:
  - Locks owned row (`SELECT ... FOR UPDATE`) to prevent racing with `/started`. Rejects `in_progress` with `409 INTERVIEW_IN_PROGRESS`; deletes otherwise (`204 No Content`).

#### Internal Agent Endpoints & Ownership Table (`include_in_schema=False`, authenticated via `X-Internal-Secret`)

- Fail-closed dependency (`verify_internal_secret`): if `INTERNAL_API_SECRET` is unset/empty, returns `503 INTERNAL_AUTH_NOT_CONFIGURED`; compares UTF-8 bytes via `hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))`, returning `401 UNAUTHORIZED` on mismatch.
- Both `GET /internal/interviews/{id}/context` (query params: `room_name`, `job_id`, `nonce`) and `POST /internal/interviews/{id}/started` (JSON body: `{ room_name, job_id, nonce }`) evaluate the same deterministic **Ownership Table** (where `agent_job_id` stores `f"{job_id}:{nonce}"`):

| DB State vs Caller `(room_name, job_id, nonce)` | Response | Agent Action |
|---|---|---|
| Row missing | `404 NOT_FOUND` | Unstarted cleanup (`delete_room()` + `shutdown()`) |
| `livekit_room_name != room_name` (stale/cancelled attempt) | `409 NOT_OWNER` | `ctx.shutdown()` ONLY — **never** delete room or post `/ended` |
| `status == "ready"` (and `interview_plan_json` present) | `/context`: `200 OK` (no state change); `/started`: atomic `ready` → `in_progress`, sets `started_at` & `agent_job_id = "{job_id}:{nonce}"`, returns `200 OK` | Continue |
| `status == "in_progress"` & same `job_id`, **same `nonce`** | `200 OK` (idempotent retry after lost network response) | Continue |
| `status == "in_progress"` & same `job_id`, **different `nonce`** | `409 AGENT_RESTARTED` (LiveKit restarted a crashed job mid-call) | Post `/ended` (`reason="agent_restart_rejected"`, `room_name`), `await ctx.delete_room()`, `ctx.shutdown()` |
| `status == "in_progress"` & **different `job_id`** | `409 NOT_OWNER` (concurrent duplicate/stale job) | `ctx.shutdown()` ONLY — **never** delete room or post `/ended` |
| `status == "completed"` | `409 INTERVIEW_ALREADY_COMPLETED` | `ctx.shutdown()` ONLY — **never** delete room or post `/ended` |
| `status in ("queued", "generating_plan", "failed")` or null plan | `409 INTERVIEW_NOT_STARTABLE` | Unstarted cleanup (`delete_room()` + `shutdown()`) |

- **`POST /internal/interviews/{interview_id}/ended`**:
  - Body: `{ reason: str, room_name: str | None = None, duration_sec: float | None = None, final_phase: str | None = None }`.
  - Conditional `UPDATE interviews SET status = 'completed', ended_at = :now, updated_at = :now WHERE id = :id AND status = 'in_progress' AND (:room_name IS NULL OR livekit_room_name = :room_name)`.
  - Returns `200 OK` idempotently if already `completed` or room already moved on; `404` if interview doesn't exist.

### 3. Voice Agent Startup Order, Security & Reconnect Grace (`apps/agent`)

- **Settings (`apps/agent/src/caliber_agent/config.py`):**
  - Add `env_ignore_empty=True` to `SettingsConfigDict` so blank env vars (`RECONNECT_GRACE_SECONDS=`) never crash startup.
  - Fields: `api_base_url: str = ""`, `internal_api_secret: str = ""`, `livekit_agent_name: str = "caliber-interviewer"`, `reconnect_grace_seconds: int = 60`.
- **Exact Web-Mode Startup Sequence (`apps/agent/src/caliber_agent/server.py`):**
  - `@server.rtc_session(agent_name=get_settings().livekit_agent_name, on_session_end=on_session_end)`.
  - Generate `process_nonce = uuid4().hex[:12]`, `job_id = (ctx.job.id or "").strip() or uuid4().hex[:12]`, `room_name = ctx.job.room.name or ctx.room.name`, and parse `interview_id` & `candidate_user_id` from `ctx.job.metadata`.
  - Maintain a job-level lifecycle tracker (`_ACTIVE_WEB_JOBS[job_key] = WebJobTracker(interview_id, room_name, started_confirmed=False, ended_notified=False)`) so `on_session_end` and exception handlers never depend on `ctx.primary_session` being set!
  - **Live Web Room Mode (`interview_id` present):**
    1. **Fetch context:** `GET /internal/interviews/{id}/context?room_name=...&job_id=...&nonce=...` (`10s` timeout, up to 2 retries on transient 5xx/connect errors).
       - `409 AGENT_RESTARTED` → post `/ended` (`reason="agent_restart_rejected"`, `room_name`), `await ctx.delete_room()`, `ctx.shutdown(...)`, return.
       - `409 NOT_OWNER` / `409 INTERVIEW_ALREADY_COMPLETED` → `ctx.shutdown(...)` ONLY, return.
       - Other failure (`404`, `401`, `409 INTERVIEW_NOT_STARTABLE`, exhausted retries) → `await ctx.delete_room()`, `ctx.shutdown(reason="context_fetch_failed")`, return (interview stays `ready`!).
    2. **Pre-build session & handlers BEFORE `/started`:** Construct `InterviewState(brief=brief, session_id=session_id, interview_id=interview_id)`, build `AgentSession` + `tts.prewarm()` (`build_voice_session`), instantiate `ReconnectGraceController`, and register `ctx.room` & `@session.on("close")` handlers (inactive until `controller.activate()`, so zero events are missed and any config error like missing `SARVAM_API_KEY` fails BEFORE `/started` while row is still `ready`!). On any error here: `await ctx.delete_room()`, `ctx.shutdown(...)`, return.
    3. **Connect & wait for candidate:** `await ctx.connect()`, then `await asyncio.wait_for(ctx.wait_for_participant(identity=candidate_user_id), timeout=45)`. On timeout/error: `await ctx.delete_room()`, `ctx.shutdown(reason="candidate_never_joined")`, return (row stays `ready`!).
    4. **Atomic `/started` handshake:** `POST /internal/interviews/{id}/started` with `{ room_name, job_id, nonce }` (`10s` timeout, up to 2 retries on transient 5xx/network errors — idempotent on same `(job_id, nonce)`!).
       - `200 OK` → set `tracker.started_confirmed = True`!
       - `409 AGENT_RESTARTED` → post `/ended` (`reason="agent_restart_rejected"`, `room_name`), `await ctx.delete_room()`, `ctx.shutdown(...)`, return.
       - `409 NOT_OWNER` / `409 INTERVIEW_ALREADY_COMPLETED` → `ctx.shutdown(...)` ONLY, return.
       - Non-409 error (exhausted retries, `503`, `401`, `404`) → `await ctx.delete_room()`, `ctx.shutdown(reason="started_handshake_failed")`, return.
    5. **Guarded live execution (`try ... except BaseException:` once `tracker.started_confirmed = True`):**
       - Activate `ReconnectGraceController` and arm the hard max-call-duration timer (`(brief.target_duration_min + 15) * 60`s).
       - Immediately check room & candidate presence after `/started`:
         - If `ctx.room` already disconnected → trigger shutdown immediately.
         - If `candidate_user_id` is not currently in `ctx.room.remote_participants` (dropped during `/started` HTTP round-trip) → immediately start the `60s` grace timer!
       - Call `await session.start(..., session_host=False, room_options=RoomOptions(close_on_disconnect=False, delete_room_on_close=True, participant_identity=candidate_user_id, text_input=False), record=False)`.
       - On any `BaseException` after `started_confirmed = True`: close local recorder if any, post `/ended` (if not already sent), `await ctx.delete_room()`, and re-raise!
  - **Standalone Local Mode (`interview_id` absent — `lk agent console`, `lk agent debugger`):**
    - Falls back to `load_interview_brief(settings.resolved_fixture_path())` with `close_on_disconnect=True` — zero regression to Module 1 terminal testing.
- **Reconnect Grace Controller (`apps/agent/src/caliber_agent/reconnect.py`):**
  - Tracks `active: bool`, `closing: bool`, `grace_task: asyncio.Task | None`, `max_duration_task: asyncio.Task | None`, and pauses `InterviewState`'s topic elapsed time clock while disconnected (`pause_topic_timer()` / `resume_topic_timer()`).
  - On candidate `participant_disconnected`:
    - Ignore if not `active`, non-candidate, or `closing` is `True`.
    - On `rtc.DisconnectReason.ROOM_DELETED`: mark `closing = True`, cancel timers, call `session.shutdown(drain=False)` immediately.
    - Otherwise (refresh / network drop): pause topic timer, **schedule the `reconnect_grace_seconds` (`60s`) timer task FIRST**, then call `session.interrupt(force=True)` inside `try / except Exception`.
  - On candidate `participant_connected`:
    - Ignore if not `active`, `closing` is `True`, or no grace task is pending.
    - Cancel grace task, resume topic timer, and call `session.generate_reply(instructions="The candidate briefly disconnected and just rejoined. Welcome them back in one brief warm sentence and smoothly resume the current question without restarting the interview.")` wrapped in `try / except Exception` (safe if goodbye is draining).
  - On `ctx.room.on("disconnected")` or `@session.on("close")`: mark `closing = True`, cancel grace & max-duration timers, ensure `session.shutdown(drain=False)`.
- **AI Disclosure & Module 4 Wrap-Up Prompts (`apps/agent/src/caliber_agent/prompts.py`, `agents.py`):**
  - Update `build_intro_instructions` and `IntroAgent.on_enter` so the interviewer explicitly introduces itself as **Caliber AI's AI technical interviewer** (never impersonating a human).
  - Update `build_wrap_up_instructions` and `WrapUpAgent.on_enter` so closing remarks thank the candidate warmly without promising a feedback report "will be ready shortly" (until Module 5 ships).
- **`on_session_end` Ordering (`apps/agent/src/caliber_agent/server.py`):**
  - Pop the job-level `WebJobTracker` first (independent of `ctx.primary_session`!). If `tracker.started_confirmed and not tracker.ended_notified`: **call `POST /internal/interviews/{id}/ended` FIRST** (before running local MP3 downmix via `asyncio.to_thread`), setting `tracker.ended_notified = True`.
  - Then, if `ctx.primary_session` exists, export local `recording.mp3` + `session_export.json` into `.local_runs/<session_id>/` unchanged.

### 4. Browser UI Design Contract (`apps/web`)

Reference-led studio call design (Zoom / modern voice-interview green rooms) built strictly on Caliber AI's existing HeroUI v3 + Tailwind v4 semantic tokens — zero generic purple gradients or AI clutter.

#### Layout & Page Metadata (`apps/web/src/app/interviews/[id]/page.tsx`)
- Page `<title>`: `"Mock Interview — Caliber AI"` (removes `"Interview Plan Preview"`).
- Move the standard top navbar (`BrandMark`, `Dashboard`, `New Interview`, `SignOutButton`) and `max-w-5xl` container inside the client shell so active live calls render a **true full-viewport (`min-h-screen`) distraction-free call canvas** with no stray navigation links clickable mid-call.

#### Screen States on `/interviews/[id]`
1. **Preparing (`queued` / `generating_plan`):** Calm studio preparation card with spinner and live polling via `usePollingResource`.
2. **Failed (`failed`):** Error callout + existing **Retry** button + link to `/interviews/new`.
3. **Pre-Call Check Lobby (`ready`):**
   - Two-column desktop / single-column mobile studio layout (`grid-cols-1 lg:grid-cols-12`):
     - **Primary readiness panel:** Role title, company, target duration badge, clear **AI Interviewer & Voice Recording Disclosure**, required consent checkbox (*"I understand this is an AI-conducted mock interview and consent to my voice audio being recorded for practice feedback"*), and live **Microphone Check** card with real-time Web Audio `AnalyserNode` smooth volume bar + permission recovery instructions.
     - **Audio device setup panel:**
       - **Microphone** selector (`audioinput`, live switching, listens to `devicechange`).
       - **Speaker** selector (`audiooutput`, graceful "System default speaker" fallback when `setSinkId` is unsupported) + **"Test Speaker"** button playing a gentle synthesized Web Audio chime.
       - Primary CTA: **"Join Interview"** (disabled until recording consent is checked and mic permission is not blocked). Clicking Join calls `POST /api/interviews/{id}/join` inside the click handler (preserving user-gesture audio unlock), saves chosen device IDs in `sessionStorage`, stops preview `MediaStream` tracks cleanly, and mounts `LiveInterviewStage`.
4. **Fast Rejoin Banner (`in_progress`):**
   - Streamlined **one-click "Rejoin Interview" card** (pre-loading saved mic/speaker from `sessionStorage` and skipping the mandatory mic check so the `60s` grace window isn't wasted, with an optional expandable "Change audio devices" drawer). If `/join` returns `409 INTERVIEW_ALREADY_COMPLETED`, immediately refetch and render **Interview Complete**.
5. **Live Voice Call Stage (Full-Viewport Studio View):**
   - Freeze `<LiveKitRoom>` `options` at Join time (`useMemo` keyed only on join token) so mid-call device switching exclusively calls `room.switchActiveDevice(...)` without recreating the `Room` instance.
   - **Top bar:** Role title (and company), live connection pill (`Connecting…` / `Live` / `Reconnecting…`), and monospace elapsed timer (`MM:SS`). **Zero phase/topic indicators.**
   - **Center call stage:**
     - **Interviewer tile (primary):** Calm studio avatar/ring + reactive audio visualizer driven by **`useVoiceAssistant()`** (`audioTrack` + `state`: `Connecting interviewer…` / `Listening` / `Thinking` / `Speaking`, text + icon — never color alone).
     - **Candidate tile (companion):** Candidate initials/name, live mic activity ring, explicit `Muted` indicator when muted.
     - **Autoplay recovery bar** (only when `canPlaybackAudio === false`): **"Enable Audio"** button calling `room.startAudio()`.
     - **20-second interviewer-join timeout:** If the agent hasn't joined within `20s`, surface a **"Couldn't connect to interviewer"** warning with:
       - **Retry** button: disconnects cleanly, calls `POST /api/interviews/{id}/end` (deletes stuck room + clears `livekit_room_name` while leaving `ready` intact), then calls `POST /api/interviews/{id}/join` (mints fresh per-attempt room & dispatch token) and reconnects!
       - **Cancel** button: disconnects cleanly, calls `POST /api/interviews/{id}/end` (leaves `ready` intact), and returns to `PreCallLobby`.
   - **Optional Live Captions (`CC`, OFF by default):** Collapsible right side-panel on desktop / bottom drawer on mobile powered by `useTranscriptions()` (`lk.transcription`), merging interim/final updates by `lk.segment_id`, labeled *Interviewer* vs *You*.
   - **Floating Zoom-style bottom control dock:**
     - **Mute / Unmute Mic** (`aria-pressed`, keyboard shortcut `M` ignored inside inputs)
     - **Audio Devices** popover (mid-call `room.switchActiveDevice` for mic & speaker)
     - **Captions (`CC`)** toggle (`aria-pressed`)
     - **End Interview** danger button → HeroUI `AlertDialog` confirmation → calls `POST /api/interviews/{id}/end` and transitions cleanly.
   - **Fresh-Status Disconnect Branching (never rely on stale cached `ready` status!):**
     - `DisconnectReason.DUPLICATE_IDENTITY` → **"Opened in another tab"** view (no auto-rejoin, no completion screen).
     - Any other disconnect → immediately enter **"Wrapping up / Checking interview status..."** state and **always refetch `GET /api/interviews/{id}` fresh** before branching:
       - Fresh status `completed` → **Interview Complete**.
       - Fresh status `ready` → **"Couldn't start interview"** view with **Try Again** button returning to `PreCallLobby` (NOT "Interview Complete").
       - Fresh status `in_progress` after `ROOM_DELETED` (or candidate End) → run dedicated **Wrapping-Up poller** (`1s` interval up to `15s` — independent of `usePollingResource`) until `completed`; if still `in_progress` after `15s`, call idempotent `POST /api/interviews/{id}/end` and transition to **Interview Complete**.
       - Fresh status `in_progress` after unexpected disconnect (not `ROOM_DELETED`) → transition to **Fast Rejoin** screen.
6. **Post-Call Completion Screen (`completed`):**
   - Confirmation card showing role, company, elapsed call duration (`started_at` → `ended_at`), clear note that AI feedback reports & synced audio playback arrive in Module 5, and CTAs for **Back to Dashboard** and **Start Another Interview**.

### 5. GCP Deployment & Terraform Parity (`infra/`)

- **`infra/terraform/secrets.tf`:** Add Terraform-managed `random_password.internal_api_secret` + `google_secret_manager_secret.internal_api_secret` + version (zero manual `gcloud` setup).
- **`infra/terraform/iam.tf`:** Grant `roles/secretmanager.secretAccessor` to `api` for `livekit_url`, `livekit_api_key`, `livekit_api_secret`, `internal_api_secret`; grant `agent` access to `internal_api_secret`.
- **`infra/terraform/cloud_run.tf`:** Mount `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `INTERNAL_API_SECRET`, `LIVEKIT_AGENT_NAME="caliber-interviewer"`, `LIVEKIT_AGENT_DEPLOYMENT=""`, and `RECONNECT_GRACE_SECONDS="60"` on `api`, and add the new IAM members + `google_secret_manager_secret_version.internal_api_secret` to `api`'s `depends_on`.
- **`infra/terraform/agent_vm.tf` & `templates/agent-cloud-init.yaml.tftpl`:** Fetch `INTERNAL_API_SECRET` into `/run/caliber-agent.env`, set `API_BASE_URL = local.api_run_url`, `LIVEKIT_AGENT_NAME="caliber-interviewer"`, `RECONNECT_GRACE_SECONDS="60"`, and add `agent_internal_api_secret` IAM + secret version to `agent`'s `depends_on`.
- **Zero-downtime migration-first rollout (`infra/scripts/deploy.sh` & `docs/deployment.md`):**
  - When `SKIP_MIGRATE != "true"`, first run targeted apply for the migration jobs only:
    ```bash
    terraform -chdir="${TF_DIR}" apply -input=false -auto-approve "${TF_VARS[@]}" \
      -var="deploy_services=true" \
      -target='google_cloud_run_v2_job.migrate_auth[0]' \
      -target='google_cloud_run_v2_job.migrate_api[0]'
    ```
    execute `migrate_auth` and `migrate_api` (`--wait`), and **then** run the full `terraform apply -var="deploy_services=true"` rolling out `web`, `api`, `worker`, and `agent`.
  - Document the pre-deploy check ensuring no active `in_progress` interviews before replacing the agent VM, and note explicitly that production recordings in `/tmp/caliber_runs` inside the `--rm` container are ephemeral until Module 5 wires GCS upload.

## Project Structure

```
.env.example                                            # INTERNAL_API_SECRET, API_BASE_URL, LIVEKIT_AGENT_NAME, LIVEKIT_AGENT_DEPLOYMENT, RECONNECT_GRACE_SECONDS

apps/api/
├── pyproject.toml                                      # Add livekit-api via uv add
├── alembic/versions/<rev>_add_interview_room_fields.py # Nullable livekit_room_name, agent_job_id, started_at, ended_at, recording_consent_accepted_at, recording_consent_version
├── src/caliber_api/
│   ├── config.py                                       # LiveKit + deployment + internal_api_secret + reconnect_grace_seconds settings
│   ├── models/enums.py                                 # Add IN_PROGRESS, COMPLETED to InterviewStatus
│   ├── models/interview.py                             # Add room, agent_job_id, timing, and recording consent columns
│   ├── services/livekit_service.py                     # NEW: 5-min AccessToken (can_publish_data=False, mic-only, deployment), list_rooms, delete_room
│   ├── routes/interviews.py                            # Blind GET, POST /join (consent version + per-attempt room + lock-free rejoin), POST /end (resets room on ready), FOR UPDATE DELETE
│   ├── routes/internal_interviews.py                   # NEW: include_in_schema=False, UTF-8 byte secret check, ownership table across /context, /started, /ended
│   ├── worker/reaper.py                                # Sweep stale in_progress interviews (>2h) to completed
│   └── main.py                                         # Mount internal_interviews router
└── tests/
    ├── test_interview_routes.py                        # Blind GET, consent version, double-/join, rejoin, /end racing /started, DELETE lock guard
    ├── test_internal_interviews.py                     # NEW: Secret auth, full ownership table (idempotent retry, AGENT_RESTARTED, NOT_OWNER), /ended room check
    ├── test_livekit_service.py                         # NEW: Restricted grants, 5-min TTL, deployment dispatch vs rejoin, list_rooms, delete_room
    └── test_worker.py                                  # Update reaper test for stale in_progress sweep

apps/agent/
├── pyproject.toml                                      # Add httpx via uv add
├── src/caliber_agent/
│   ├── config.py                                       # env_ignore_empty=True; api_base_url, internal_api_secret, livekit_agent_name, reconnect_grace_seconds
│   ├── state.py                                        # interview_id + pause_topic_timer() / resume_topic_timer() during reconnect grace
│   ├── prompts.py                                      # AI interviewer disclosure in intro; Module 4 accurate closing in wrap-up
│   ├── agents.py                                       # Align IntroAgent/WrapUpAgent spoken cues with AI disclosure & Module 4 closing
│   ├── api_client.py                                   # NEW: Async httpx client for /context, /started, and best-effort /ended with typed ownership errors
│   ├── reconnect.py                                    # NEW: ReconnectGraceController (timer-first, force interrupt, safe welcome-back, ROOM_DELETED, max-call cap)
│   └── server.py                                       # Explicit agent_name, pre-build before /started, job-level started flag, session_host=False, /ended before MP3
└── tests/
    ├── test_api_client.py                              # NEW: Mocked httpx tests for /context, /started (200/idempotent/AGENT_RESTARTED/NOT_OWNER), and /ended
    └── test_reconnect.py                               # NEW: Full startup order, stale job, kill-9 restart, exception post-/started, timer-first, ROOM_DELETED, max-call cap

apps/web/
├── package.json                                        # Add livekit-client, @livekit/components-react via pnpm add
└── src/
    ├── lib/intake-api.ts                               # Blind InterviewDetail (+ timing/consent fields), joinInterview(), endInterview()
    ├── components/intake/status-chip.tsx               # Add in_progress and completed statuses
    ├── hooks/use-audio-devices.ts                      # NEW: Mic/speaker enumeration, live AnalyserNode meter, speaker chime + setSinkId fallback
    ├── components/interview-room/
    │   ├── pre-call-lobby.tsx                          # NEW: AI disclosure + consent checkbox + mic meter + mic/speaker pickers + Join / fast Rejoin
    │   ├── live-interview-stage.tsx                    # NEW: Frozen-options LiveKitRoom, RoomAudioRenderer, autoplay/20s retry (/end -> /join), DUPLICATE_IDENTITY & fresh-refetch branching
    │   ├── call-stage-canvas.tsx                       # NEW: Zoom-style interviewer visualizer (useVoiceAssistant) + candidate tile + MM:SS timer
    │   ├── captions-drawer.tsx                         # NEW: Toggleable CC captions powered by useTranscriptions()
    │   ├── call-control-dock.tsx                       # NEW: Mute (M), mid-call switchActiveDevice popover, CC toggle, confirmed End Interview
    │   └── interview-complete-view.tsx                 # NEW: Post-call completion summary + Module 5 note + navigation CTAs
    └── app/
        ├── dashboard/page.tsx                          # Remove Module 4 coming-soon card
        ├── dashboard/recent-interviews-card.tsx        # Update labels & contextual status actions
        ├── interviews/new/interview-setup-client.tsx   # Update CTA copy ("Prepare Interview")
        └── interviews/[id]/
            ├── page.tsx                                # Title "Mock Interview — Caliber AI"; hand full-viewport chrome control to client shell
            └── interview-plan-client.tsx               # State machine: Preparing / PreCallLobby / FastRejoin / LiveInterviewStage / WrappingUp (15s -> /end fallback) / Complete

infra/
├── scripts/deploy.sh                                   # Targeted migrate_auth & migrate_api apply + execute BEFORE full terraform apply
└── terraform/
    ├── secrets.tf                                      # Terraform-managed random internal_api_secret
    ├── iam.tf                                          # Grant api LiveKit + internal_api_secret; agent internal_api_secret
    ├── cloud_run.tf                                    # Mount LiveKit + internal secret + deployment + grace envs + depends_on on api
    ├── agent_vm.tf                                     # Pass internal_api_secret, api_base_url (local.api_run_url), agent name & grace + depends_on
    └── templates/agent-cloud-init.yaml.tftpl           # Fetch INTERNAL_API_SECRET and write API_BASE_URL, LIVEKIT_AGENT_NAME, RECONNECT_GRACE_SECONDS
```

## Code Style

Representative verified patterns:

```python
# apps/api/src/caliber_api/services/livekit_service.py (verified against installed livekit-api)
from datetime import timedelta
import json
from livekit import api


def mint_interview_token(
    *,
    api_key: str,
    api_secret: str,
    room_name: str,
    user_id: str,
    user_name: str,
    agent_name: str | None = None,
    agent_deployment: str = "",
    interview_id: str | None = None,
    reconnect_grace_seconds: int = 60,
) -> str:
    token = (
        api.AccessToken(api_key, api_secret)
        .with_identity(user_id)
        .with_name(user_name)
        .with_ttl(timedelta(minutes=5))
        .with_grants(
            api.VideoGrants(
                room_join=True,
                room=room_name,
                can_publish=True,
                can_subscribe=True,
                can_publish_data=False,
                can_publish_sources=["microphone"],
            )
        )
    )
    if agent_name and interview_id:
        dispatch = api.RoomAgentDispatch(
            agent_name=agent_name,
            metadata=json.dumps(
                {"interview_id": interview_id, "candidate_user_id": user_id}
            ),
            **({"deployment": agent_deployment} if agent_deployment else {}),
        )
        token = token.with_room_config(
            api.RoomConfiguration(
                empty_timeout=120,
                departure_timeout=reconnect_grace_seconds + 30,
                max_participants=2,
                agents=[dispatch],
            )
        )
    return token.to_jwt()
```

```python
# apps/agent/src/caliber_agent/server.py (verified against livekit-agents 1.9.7)
await session.start(
    agent=IntroAgent(
        state=state,
        on_ready=lambda: _attach_local_recorder(session, ctx),
    ),
    room=ctx.room,
    room_options=room_io.RoomOptions(
        close_on_disconnect=not is_web_interview,
        delete_room_on_close=True,
        participant_identity=candidate_user_id if is_web_interview else NOT_GIVEN,
        text_input=False if is_web_interview else NOT_GIVEN,
    ),
    session_host=False if is_web_interview else NOT_GIVEN,
    record=False,
)
```

## Testing & Verification Strategy

1. **Backend unit & real-Postgres integration tests (`apps/api/tests`):**
   - `test_livekit_service.py`: `5 min` TTL, `can_publish_data=False`, `can_publish_sources=["microphone"]`, `departure_timeout=grace+30`, `deployment`, rejoin token without dispatch, `list_rooms`, idempotent `delete_room`.
   - `test_internal_interviews.py`: fail-closed `503`, non-ASCII-safe `401`, `include_in_schema=False`, full ownership table (`/context` & `/started`: `ready` → `200`, lost-response retry same `job_id` + same `nonce` → idempotent `200`, mid-call restart same `job_id` + new `nonce` → `409 AGENT_RESTARTED`, different `job_id` or stale `room_name` → `409 NOT_OWNER`, `completed` → `409 INTERVIEW_ALREADY_COMPLETED`), and `/ended` room-name match.
   - `test_interview_routes.py`: blind `GET`, consent version check (`422` if outdated/missing), concurrent double-`/join` staying `ready`, `/end` on `ready` clearing `livekit_room_name` and racing `/started` safely, lock-free rejoin `list_rooms` (`503` on error, conditional `completed` if gone), and `DELETE` `FOR UPDATE` guard.
   - `test_worker.py` & `alembic check`: zero drift + stale `in_progress` (>2h) sweep.
2. **Agent unit tests (`apps/agent/tests`):**
   - `test_api_client.py`: `/context`, `/started`, and `/ended` retries and typed ownership errors (`AgentRestartedError`, `NotOwnerError`).
   - `test_reconnect.py`: pre-`/started` build & handler registration, lost `/started` response retry (`200`), stale job (`409 NOT_OWNER` — no delete, no `/ended`), simulated `kill -9` restart (same `job_id`, new `nonce` → `409 AGENT_RESTARTED` → `/ended` + `delete_room`), exception between `/started` and `session.start` (guarantees `/ended` + `delete_room` via job-level started flag), candidate absent right after `/started` starts grace timer immediately, timer-first + `interrupt(force=True)` error handling, welcome-back `try/except`, paused topic timer, `ROOM_DELETED` fast shutdown, max-call-duration cap, and `/ended` posted before MP3 export.
3. **Frontend verification (`apps/web`):**
   - `pnpm --filter web typecheck && pnpm --filter web lint && pnpm --filter web build`.
   - Responsive (`320px`, `768px`, `1024px`, `1440px`), keyboard (`Tab`, `M`, `AlertDialog`), and ARIA checks.
4. **Full-stack live browser E2E & standalone console verification:**
   - Run Postgres + Redis + `fake-gcs-server` + FastAPI + ARQ worker + `lk agent dev --deployment local` + Next.js web app.
   - Test full flow: Demo Preset → Prepare Interview → blind lobby w/ AI disclosure + consent + mic meter + speaker chime → Join → live voice round + `CC` captions → mid-call refresh + one-click Rejoin within 60s → End Interview (and a second run ending via `WrapUpAgent`) → verify fresh refetch branching, DB `completed`, and `.local_runs/` export.
   - Test error flows: offline agent ("couldn't start", Retry executes `/end` → `/join`, row stays `ready`), second tab (`DUPLICATE_IDENTITY`).
   - Verify standalone `lk agent console` still runs cleanly via local fixture fallback.

## Boundaries

- **Always:**
  - Verify LiveKit SDK parameters against LiveKit Docs and installed packages.
  - Keep DB locks short — never hold `SELECT ... FOR UPDATE` across LiveKit HTTP RPCs.
  - Pass `session_host=False` and `can_publish_data=False` + `can_publish_sources=["microphone"]` on web interview rooms.
  - Disclose AI interviewer identity and require version-checked recording consent before Join (formal Legal/Compliance review required before onboarding real external users in production).
  - Release pre-call `MediaStream` tracks before LiveKit connects, and freeze `<LiveKitRoom>` `options` at Join.
  - Keep `apps/agent` free of PostgreSQL/SQLAlchemy imports.
  - Update `docs/code-map.md`, `docs/architecture.md`, `docs/deployment.md`, and `README.md`.
- **Ask first:**
  - Running `infra/scripts/deploy.sh` or mutating live GCP infrastructure.
  - Changing the `60s` default reconnect grace or `CC` default-OFF behavior.
- **Never:**
  - Expose `InterviewBrief` topics/questions/hints or live phase/topic indicators to the candidate (UI, GET API, or `lk.agent.session` data channel).
  - Delete a room or post `/ended` from a job that receives `409 NOT_OWNER`.
  - Add GCS recording upload, `transcript_turns` / `interview_reports` tables, or post-call evaluation jobs (Module 5).
  - Add camera/video tracks, text chat injection, or in-place restarting of a `completed` interview.
  - Commit `.env`, `.local_fixtures/`, or `.local_runs/`.

## Success Criteria

1. A signed-in user creates an interview and sees **zero** plan spoilers in the UI, `GET /api/interviews/{id}`, or LiveKit data channels (`session_host=False`, `can_publish_data=False`).
2. The pre-call lobby discloses the AI interviewer and recording, requires & persists versioned recording consent, shows a live mic level meter, plays a speaker test chime, and switches mic/speaker devices (with `setSinkId` fallback).
3. Clicking **Join Interview** connects via LiveKit (`LIVEKIT_AGENT_DEPLOYMENT` matching local `lk agent dev --deployment local`, empty in prod), the agent pre-builds state/handlers, connects, waits for candidate, and atomically calls `/started` (`ready` → `in_progress`) with `(room_name, job_id, nonce)`. Retries are idempotent, stale jobs never harm active calls, crash restarts close cleanly (`AGENT_RESTARTED`), and failed starts leave the interview `ready` with a clear retryable UI state.
4. During the full-viewport Zoom-style call, the UI shows interviewer audio visualizer (`useVoiceAssistant`), candidate mic tile, `MM:SS` timer, mute (`M`), mid-call device switcher (`switchActiveDevice` without dropping the room), toggleable `CC` captions (`useTranscriptions`), and confirmed **End Interview** — with **no** phase/topic indicator.
5. Refreshing mid-call pauses topic timing and holds the agent for `60s` (`departure_timeout = 90s`), supports one-click **Rejoin Interview** without burning time on the mic check, handles `DUPLICATE_IDENTITY` cleanly, refetches fresh status on disconnect (dedicated 15s wrapping-up poller with `/end` fallback), and finalizes to `completed` with `/ended` posted before local MP3 export into `.local_runs/`.
6. Standalone `lk agent console` works via local fixture fallback, `infra/scripts/deploy.sh` runs targeted migration jobs before full app rollout, and all Python, Web, and Terraform checks pass.

## Out of Scope (Deferred)

- **GCS audio upload, persistent production audio storage, `POST /internal/interviews/{id}/complete`, `transcript_turns` / `interview_events` / `interview_reports` tables, `sarvam-105b` evaluation job, and Report Page with timestamp-synced audio player** → Module 5 (`recording-and-report`). *(Production agent VM recordings in `/tmp/caliber_runs` are ephemeral until Module 5 wires GCS upload.)*
- **Cross-interview `user_memories` mistake extraction & Round 2 probing** → Module 6 (`memory-retakes`).
- **Production CSP/HSTS hardening and final V1 launch checklist** → Module 7 (`gcp-deploy`).
- **Camera/video, voice persona selector, text chat input, and live DSA code editor** → Excluded from V1 / deferred to stretch modules.

## Resolved Questions

1. **Blind API response:** Confirmed — omit `interview_plan_json` from `GET /api/interviews/{id}`; only `GET /internal/interviews/{id}/context` serves the full `InterviewBrief`.
2. **Defaults:** Confirmed — `RECONNECT_GRACE_SECONDS = 60` (`departure_timeout = 90s`), `5 min` token TTL, and `CC` captions OFF by default.
3. **Terraform & deployment parity:** Confirmed — include `infra/terraform/` secret/env wiring and targeted migration-first ordering in `infra/scripts/deploy.sh` inside Module 4.
4. **Opus 5.6 `xhigh` architecture review & re-check (all C1–C6, B1–B3, I1–I11, I-A–I-C, and M1–M6 incorporated):** Per-attempt room names (`interview-{id}-{nonce}`) reset on `ready` `/end`, `agent_job_id` (`job_id:nonce`) deterministic ownership table across `/context` & `/started`, pre-`/started` session/handler construction with job-level started flag, `session_host=False` + `can_publish_data=False`, `LIVEKIT_AGENT_DEPLOYMENT`, fresh-refetch disconnect branching with 15s wrapping-up poller + `/end` fallback, 20s Retry as `/end` → `/join`, targeted `deploy.sh` migrations before full apply, versioned recording consent, and full-viewport `page.tsx` chrome control.
