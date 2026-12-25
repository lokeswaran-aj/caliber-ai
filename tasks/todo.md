# Tasks: Voice Agent (Module 1)

> Linked plan: [tasks/plan.md](./plan.md) | Source spec: [spec/SPEC-voice-agent.md](../spec/SPEC-voice-agent.md)

## Task 1: Bootstrap `apps/agent` workspace & install latest dependencies

**Description:** Set up the root Python `uv` workspace (`pyproject.toml`, `.gitignore`, `.env.example`) and minimal `apps/agent` package, install the latest stable dependencies via `uv add` (never hand-pinning versions), and verify resolved versions and Sarvam plugin imports in Python.

**Acceptance criteria:**
- [x] `.gitignore` excludes `.env`, `.venv/`, `.local_runs/`, `.local_fixtures/`, `__pycache__/`, `node_modules/`, `.next/`.
- [x] `.env.example` documents `SARVAM_API_KEY`, `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `SARVAM_TTS_SPEAKER`, and optional `INTERVIEW_FIXTURE_PATH`.
- [x] Root `pyproject.toml` configures a `uv` workspace with `members = ["apps/agent"]` plus `ruff` and `pytest` settings.
- [x] Dependencies added via `uv add`: `livekit-agents[sarvam]`, `python-dotenv`, `pydantic-settings`, and dev deps `pytest`, `pytest-asyncio`, `ruff`.
- [x] Runtime Python check confirms resolved versions and clean imports of `livekit.agents` and `livekit.plugins.sarvam` (`STTRealtime`, `LLM`, `TTS`).

**Verification:**
- [x] Runtime import & version check via `uv run --package caliber-agent python -c ...`
- [x] Lint clean: `uv run --package caliber-agent ruff check apps/agent/`

**Dependencies:** None

**Files likely touched:**
- `.gitignore`
- `.env.example`
- `pyproject.toml`
- `uv.lock`
- `apps/agent/pyproject.toml`
- `apps/agent/src/caliber_agent/__init__.py`

**Estimated scope:** Small (5–6 files)

---

## Task 2: Add `apps/agent` config, fixtures, and code-owned `InterviewState`

**Description:** Create `apps/agent` settings (`config.py`), a lightweight `InterviewBrief` model + PII-free public Full-Stack + AI Engineer fixture (`fixtures.py`) that auto-loads a gitignored `.local_fixtures/brief.json` (tailored from your real Resume + JD + 1 sample past mistake), and the pure Python `InterviewState` dataclass (`state.py`) tracking phase, topic index, topic timing, and boundary events.

**Acceptance criteria:**
- [x] `fixtures.py` loads `.local_fixtures/brief.json` if present (gitignored, zero PII committed) and cleanly falls back to a realistic anonymized SWE/AI fixture otherwise.
- [x] `InterviewState` advances cleanly across `intro → topic 1..N → wrap_up`, logs topic boundary events with timestamps, and reports elapsed topic time so prompts can guide pacing.
- [x] Pure unit tests verify state progression, wrap-up boundary, and elapsed-time helpers without needing network access.

**Verification:**
- [x] Tests pass: `uv run --package caliber-agent pytest apps/agent/tests/test_state.py -v`
- [x] Runtime fixture loader smoke check via `uv run --package caliber-agent python -c ...`
- [x] Lint clean: `uv run --package caliber-agent ruff check apps/agent/`
- [x] Privacy check: `git status` confirms `.local_fixtures/brief.json` is ignored

**Dependencies:** Task 1

**Files likely touched:**
- `apps/agent/src/caliber_agent/config.py`
- `apps/agent/src/caliber_agent/fixtures.py`
- `apps/agent/src/caliber_agent/state.py`
- `apps/agent/tests/test_state.py`
- `.local_fixtures/brief.json` *(gitignored)*

**Estimated scope:** Medium (4–5 files)

---

## Task 3: Build `prompts.py` and 3-phase `agents.py` with workflow tests

**Description:** Write crisp, voice-native interviewer prompts (`prompts.py`) encoding calibrated senior-engineer nudging behavior (short spoken turns, no spoken markdown, push past vague answers, probe remembered past mistakes) and implement `IntroAgent`, `TechnicalInterviewerAgent` (with `advance_topic` refreshing per-topic instructions), and `WrapUpAgent` (`agents.py`), verified by automated LiveKit agent tests.

**Acceptance criteria:**
- [x] `prompts.py` exposes readable, well-structured prompt builders for Intro, Technical (scoped to the active topic + nudging playbook + optional memory probe), and WrapUp.
- [x] `IntroAgent` hands off to `TechnicalInterviewerAgent` via `start_technical_round`.
- [x] `TechnicalInterviewerAgent.advance_topic` updates `InterviewState`, refreshes instructions to the next topic, and hands off to `WrapUpAgent` after the final topic.
- [x] Automated tests verify handoffs, instruction updates, and an off-topic/guard path.

**Verification:**
- [x] Tests pass: `uv run --package caliber-agent pytest apps/agent/tests/test_workflow.py -v`
- [x] Lint clean: `uv run --package caliber-agent ruff check apps/agent/`

**Dependencies:** Task 2

**Files likely touched:**
- `apps/agent/src/caliber_agent/prompts.py`
- `apps/agent/src/caliber_agent/agents.py`
- `apps/agent/tests/test_workflow.py`

**Estimated scope:** Small–Medium (3 files)

---

## Checkpoint: Agent Logic & Prompts Review
- [x] All unit and workflow tests pass
- [x] Walk through `state.py`, `prompts.py`, and `agents.py` with the user so every prompt & handoff is clear

---

## Task 4: Implement `recording.py` (SessionReport → timestamped export + mono MP3 audio)

**Description:** Build `recording.py` to convert LiveKit's `SessionReport` (`chat_history`, per-message `started_speaking_at`/`stopped_speaking_at`, `audio_recording_path`, `audio_recording_started_at`) plus `InterviewState` events into a clean timestamped `session_export.json` and downmix the recorded stereo OGG audio into centered mono `recording.mp3` (with raw-copy fallback on decode error) inside `.local_runs/<session_id>/`.

**Acceptance criteria:**
- [x] Computes `start_offset_sec` and `end_offset_sec` relative to `audio_recording_started_at` (clamped `>= 0.0`, graceful fallback when metrics are absent).
- [x] Downmixes recorded stereo audio into centered mono `recording.mp3` (48 kHz / 64 kbps via PyAV, with guarded raw-copy fallback) and writes pretty-printed `session_export.json` into `.local_runs/<session_id>/`.
- [x] Unit tests cover normal multi-turn sessions, missing audio fallback, and offset math accuracy.

**Verification:**
- [x] Tests pass: `uv run --package caliber-agent pytest apps/agent/tests/test_recording.py -v`
- [x] Lint clean: `uv run --package caliber-agent ruff check apps/agent/`

**Dependencies:** Task 2

**Files likely touched:**
- `apps/agent/src/caliber_agent/recording.py`
- `apps/agent/tests/test_recording.py`

**Estimated scope:** Small (2 files)

---

## Task 5: Wire `server.py` + `__main__.py` (Sarvam + LiveKit + local RecorderIO), live test & `docs/code-map.md`

**Description:** Connect the verified Sarvam pipeline (`STTRealtime` `saaras:v4` with `keyterms`, `sarvam-105b-conversations`, `bulbul:v4-flash` + `prewarm()`), local Silero VAD + pinned `TurnDetector(version="v1-mini")`, local-only `RecorderIO` (`record=False`, zero Cloud observability uploads), and non-blocking `on_session_end` export in `server.py` and `__main__.py`. Create `docs/code-map.md` mapping every file in the repository, then verify end-to-end via `lk agent debugger` and live `console` / `dev` voice tests.

**Acceptance criteria:**
- [x] `python -m caliber_agent --help` runs cleanly and supports `console`, `dev`, and `start` subcommands.
- [x] `tts.prewarm()` runs inside the job entrypoint, and `STTRealtime` passes technical `keyterms` from the loaded brief.
- [x] `on_session_end` writes both playable centered mono `recording.mp3` (via local-only `RecorderIO`, with `record=False`) and `session_export.json` to `.local_runs/<session_id>/`.
- [x] `docs/code-map.md` lists every file with a 1-line responsibility summary.

**Verification:**
- [x] All tests pass: `uv run --package caliber-agent pytest apps/agent/tests -v`
- [x] Lint & format clean: `uv run --package caliber-agent ruff check apps/agent/` and `ruff format --check apps/agent/`
- [x] Automated live verification: run `lk agent debugger` through `Intro → Technical → WrapUp` → inspect tool calls, logs, and `.local_runs/<session_id>/session_export.json`.
- [x] Live voice verification (user): run `lk agent console apps/agent/src/caliber_agent/server.py` (and `lk agent dev`), play back `recording.mp3`, and inspect `session_export.json` timestamps.

**Dependencies:** Task 3, Task 4

**Files likely touched:**
- `apps/agent/src/caliber_agent/server.py`
- `apps/agent/src/caliber_agent/__main__.py`
- `docs/code-map.md`

**Estimated scope:** Small (3 files)

---

## Checkpoint: Module 1 (`voice-agent`) Complete
- [x] All tests and lint pass
- [x] `lk agent debugger` live run passes end-to-end
- [x] Live voice interview feels natural, nudges effectively, and produces playable mono MP3 audio + synced timestamps
- [x] Clean atomic commits on `main`
- [x] Ready to move to Module 2 (`backend-foundation`)
