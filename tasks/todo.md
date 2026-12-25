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
- [ ] `fixtures.py` loads `.local_fixtures/brief.json` if present (gitignored, zero PII committed) and cleanly falls back to a realistic anonymized SWE/AI fixture otherwise.
- [ ] `InterviewState` advances cleanly across `intro → topic 1..N → wrap_up`, logs topic boundary events with timestamps, and reports elapsed topic time so prompts can guide pacing.
- [ ] Pure unit tests verify state progression, wrap-up boundary, and elapsed-time helpers without needing network access.

**Verification:**
- [ ] Tests pass: `uv run --package caliber-agent pytest apps/agent/tests/test_state.py -v`
- [ ] Runtime fixture loader smoke check via `uv run --package caliber-agent python -c ...`
- [ ] Lint clean: `uv run --package caliber-agent ruff check apps/agent/`
- [ ] Privacy check: `git status` confirms `.local_fixtures/brief.json` is ignored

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
- [ ] `prompts.py` exposes readable, well-structured prompt builders for Intro, Technical (scoped to the active topic + nudging playbook + optional memory probe), and WrapUp.
- [ ] `IntroAgent` hands off to `TechnicalInterviewerAgent` via `start_technical_round`.
- [ ] `TechnicalInterviewerAgent.advance_topic` updates `InterviewState`, refreshes instructions to the next topic, and hands off to `WrapUpAgent` after the final topic.
- [ ] Automated tests verify handoffs, instruction updates, and an off-topic/guard path.

**Verification:**
- [ ] Tests pass: `uv run --package caliber-agent pytest apps/agent/tests/test_workflow.py -v`
- [ ] Lint clean: `uv run --package caliber-agent ruff check apps/agent/`

**Dependencies:** Task 2

**Files likely touched:**
- `apps/agent/src/caliber_agent/prompts.py`
- `apps/agent/src/caliber_agent/agents.py`
- `apps/agent/tests/test_workflow.py`

**Estimated scope:** Small–Medium (3 files)

---

## Checkpoint: Agent Logic & Prompts Review
- [ ] All unit and workflow tests pass
- [ ] Walk through `state.py`, `prompts.py`, and `agents.py` with the user so every prompt & handoff is clear

---

## Task 4: Implement `recording.py` (SessionReport → timestamped export + audio save)

**Description:** Build `recording.py` to convert LiveKit's `SessionReport` (`chat_history`, per-message `started_speaking_at`/`stopped_speaking_at`, `audio_recording_path`, `audio_recording_started_at`) plus `InterviewState` events into a clean timestamped `session_export.json` and copy the recorded audio file into `.local_runs/<session_id>/`.

**Acceptance criteria:**
- [ ] Computes `start_offset_sec` and `end_offset_sec` relative to `audio_recording_started_at` (clamped `>= 0.0`, graceful fallback when metrics are absent).
- [ ] Copies recorded audio file (when present) and writes pretty-printed `session_export.json` into `.local_runs/<session_id>/`.
- [ ] Unit tests cover normal multi-turn sessions, missing audio fallback, and offset math accuracy.

**Verification:**
- [ ] Tests pass: `uv run --package caliber-agent pytest apps/agent/tests/test_recording.py -v`
- [ ] Lint clean: `uv run --package caliber-agent ruff check apps/agent/`

**Dependencies:** Task 2

**Files likely touched:**
- `apps/agent/src/caliber_agent/recording.py`
- `apps/agent/tests/test_recording.py`

**Estimated scope:** Small (2 files)

---

## Task 5: Wire `server.py` + `__main__.py` (Sarvam + LiveKit + RecorderIO), live chat test & `docs/code-map.md`

**Description:** Connect the verified Sarvam pipeline (`STTRealtime` `saaras:v4` with `keyterms`, `sarvam-105b-conversations`, `bulbul:v4-flash` + `prewarm()`), `AgentSession(vad=None, ...)`, `RecorderIO` audio capture, and `on_session_end` export in `server.py` and `__main__.py`. Create `docs/code-map.md` mapping every file in the repository, then test the real agent end-to-end in chat mode via `lk agent debugger`.

**Acceptance criteria:**
- [ ] `python -m caliber_agent --help` runs cleanly and supports `console` and `dev` subcommands.
- [ ] `tts.prewarm()` runs inside the job entrypoint, and `STTRealtime` passes technical `keyterms` from the loaded brief.
- [ ] `on_session_end` writes both playable mixed call audio and `session_export.json` to `.local_runs/<session_id>/` (attaching `RecorderIO` directly if `record={"audio": True}` requires Cloud observability).
- [ ] `docs/code-map.md` lists every file with a 1-line responsibility summary.

**Verification:**
- [ ] All tests pass: `uv run --package caliber-agent pytest apps/agent/tests -v`
- [ ] Lint clean: `uv run --package caliber-agent ruff check apps/agent/`
- [ ] Automated live chat verification: run `lk agent debugger start` → multi-turn `say` through `Intro → Technical → WrapUp` → inspect tool calls, logs, and `.local_runs/<session_id>/session_export.json`.
- [ ] Live voice verification (user): run `uv run --package caliber-agent python -m caliber_agent console` (and optionally `dev` against LiveKit Cloud), play back the recorded audio file, and inspect `session_export.json` timestamps.

**Dependencies:** Task 3, Task 4

**Files likely touched:**
- `apps/agent/src/caliber_agent/server.py`
- `apps/agent/src/caliber_agent/__main__.py`
- `docs/code-map.md`

**Estimated scope:** Small (3 files)

---

## Checkpoint: Module 1 (`voice-agent`) Complete
- [ ] All tests and lint pass
- [ ] `lk agent debugger` live chat run passes end-to-end
- [ ] Live voice interview feels natural, nudges effectively, and produces playable mixed audio + synced timestamps
- [ ] Clean atomic commits on `main`
- [ ] Ready to move to Module 2 (`backend-foundation`)
