# Spec: Voice Agent — V1

- **Module ID:** `voice-agent` (from [capability-map.md](./capability-map.md))
- **Status:** Approved (2026-12-25)

## Objective

Build a working, live English **real-time voice technical interviewer** in `apps/agent` (inside our root `uv` workspace) using **LiveKit Agents** and **Sarvam AI** (`saaras:v4` STT, `sarvam-105b-conversations` LLM, `bulbul:v4-flash` TTS). We intentionally keep Module 1 focused on **`apps/agent` alone** — no premature shared cross-service schema package, API, DB, or web scaffold — so we verify real LiveKit + Sarvam runtime behavior and audio recording first, then extract shared contracts in Module 2 grounded in real observed session exports.

During a session, the interviewer loads a realistic **static SWE / AI / ML Resume + Job Description + sample past-mistake memory** (via a lightweight internal `InterviewBrief` model) and:
1. Greets the candidate briefly (`IntroAgent`) and hands off into the technical round.
2. Runs a focused technical round (`TechnicalInterviewerAgent`) probing resume projects, JD technical depth, and one remembered past mistake — actively **nudging and pushing** when a candidate gives a vague or incomplete answer, without calling slow analytics tools mid-call.
3. Advances cleanly topic-by-topic via one lightweight flow-control tool (`advance_topic`) backed by code-owned state, then hands off to `WrapUpAgent` to close smoothly.
4. Captures the full **mixed call audio recording** (`RecorderIO`) and exports the **raw timestamped session transcript + topic events + audio file** into `.local_runs/<session_id>/` on session end.

## Tech Stack

- **Python `>=3.12`** managed by **`uv`** workspace at repo root (`members = ["apps/agent"]`)
- **Dependency management rule:** Never hand-pin package versions in `pyproject.toml`; always install via `uv add` so the package manager resolves the latest stable versions, then inspect the installed SDK signatures directly.
- **Voice Agent (`apps/agent`) dependencies (installed via `uv add`):**
  - `livekit-agents[sarvam]`
  - `av`
  - `pydantic`
  - `pydantic-settings`
  - `python-dotenv`
- **Dev & Test (installed via `uv add --dev`):** `pytest`, `pytest-asyncio`, `ruff`
- **Sarvam Products Used (3 products live on Day 1!):**
  - **Saaras** (`saaras:v4` via `sarvam.STTRealtime`)
  - **Sarvam 105B** (`sarvam-105b-conversations` via `sarvam.LLM`)
  - **Bulbul** (`bulbul:v4-flash` via `sarvam.TTS`)

## Commands

```bash
# 1. Sync Python workspace dependencies
uv sync --all-packages

# 2. Run fast offline tests (no network calls) or full suite (includes @pytest.mark.live Sarvam tests)
uv run --package caliber-agent pytest apps/agent/tests -m "not live" -v
uv run --package caliber-agent pytest apps/agent/tests -v

# 3. Lint & format check
uv run --package caliber-agent ruff check apps/agent/
uv run --package caliber-agent ruff format --check apps/agent/

# 4. Automated live text/chat testing with LiveKit agent debugger
lk agent debugger start -- uv run --package caliber-agent python -m caliber_agent dev
lk agent debugger say "Hi, I'm ready to get started."

# 5. Talk to the interviewer live in your terminal (mic + speakers; local RecorderIO captures recording.mp3 automatically)
lk agent console apps/agent/src/caliber_agent/server.py

# 6. Run the worker connected to LiveKit Cloud or a self-hosted LiveKit server
lk agent dev apps/agent/src/caliber_agent/server.py
```

## Project Structure

Only **~9 small, readable Python files** inside `apps/agent`:

```
caliber-ai/
├── .gitignore                         # .env, .venv/, __pycache__/, .local_runs/, .local_fixtures/, console-recordings/, node_modules/, .next/
├── .env.example                       # SARVAM_API_KEY, LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET, SARVAM_TTS_SPEAKER, INTERVIEW_FIXTURE_PATH
├── pyproject.toml                     # uv workspace root (members = ["apps/agent"]) + ruff/pytest settings
├── .local_fixtures/                   # Gitignored personal Resume/JD brief override (never committed to public repo)
│   └── brief.json                     # Built from your real Resume + JD for realistic local practice
├── docs/
│   └── code-map.md                    # Living feature → file guide (updated every slice)
└── apps/
    └── agent/
        ├── pyproject.toml
        ├── src/caliber_agent/
        │   ├── __init__.py
        │   ├── __main__.py            # CLI entrypoint (`python -m caliber_agent console|dev|start`)
        │   ├── config.py              # Pydantic Settings (SARVAM_API_KEY, optional voice override, workspace-relative paths)
        │   ├── fixtures.py            # Lightweight InterviewBrief model + PII-free public fixture + .local_fixtures/brief.json loader
        │   ├── state.py               # Code-owned InterviewState (session.userdata): topic index, topic timing, phase/topic log
        │   ├── prompts.py             # Clean, inspectable prompt builders for Intro, Technical (per-topic + nudging rubric), WrapUp
        │   ├── agents.py              # IntroAgent, TechnicalInterviewerAgent (on_user_turn_completed + advance_topic), WrapUpAgent (end_interview)
        │   ├── recording.py           # SessionReport → timestamped transcript/events JSON + centered mono recording.mp3 (raw-copy fallback)
        │   └── server.py              # AgentServer, inline Sarvam STT/LLM/TTS + Silero VAD + TurnDetector(v1-mini), prewarm(), local RecorderIO, on_session_end
        └── tests/
            ├── conftest.py            # Shared FakeClock and sample_brief fixtures
            ├── test_state.py          # Pure unit tests for fixtures, InterviewState progression, settings, and pipeline wiring
            ├── test_workflow.py       # Offline prompt/pacing/tool unit tests + @pytest.mark.live AgentSession turn tests
            └── test_recording.py      # Unit tests for SessionReport offset math, mono MP3 downmix, and local export
```

## Code Style

- Explicit type annotations everywhere, small focused functions, zero giant monolith prompts.
- Prompts live in their own file (`prompts.py`) with clear sections so you can read, study, and tune them without hunting through SDK plumbing.
- Code owns state transitions; the LLM focuses on conversation and technical probing:

```python
from livekit.agents import Agent, RunContext, function_tool

from caliber_agent.prompts import build_technical_instructions
from caliber_agent.state import InterviewState


class TechnicalInterviewerAgent(Agent):
    def __init__(self, state: InterviewState, chat_ctx=None) -> None:
        super().__init__(
            instructions=build_technical_instructions(state),
            chat_ctx=chat_ctx,
        )
        self._state = state
        self._budget_notified_topics: set[str] = set()
        self._last_advance_speech_handle: object | None = None

    @function_tool()
    async def advance_topic(
        self,
        context: RunContext[InterviewState],
        outcome_summary: str,
    ) -> WrapUpAgent | str:
        """Finish the active topic and fetch the next topic (or hand off to wrap-up)."""
        speech_handle = getattr(context, "speech_handle", None)
        if speech_handle is not None and speech_handle is self._last_advance_speech_handle:
            return "Topic already advanced in this turn."
        self._last_advance_speech_handle = speech_handle

        state = context.userdata
        has_next = state.advance_topic(outcome_summary)
        if not has_next:
            return WrapUpAgent(
                state=state,
                chat_ctx=self.chat_ctx.copy(exclude_instructions=True),
            )
        # Refresh instructions with ONLY the new current topic so context stays small
        await self.update_instructions(build_technical_instructions(state))
        next_topic = state.current_topic
        assert next_topic is not None
        return (
            f"Advanced to topic {state.current_topic_number} of {state.total_topics}: "
            f"{next_topic.title}. Opening question: {next_topic.opening_question}"
        )
```

## Testing & Runtime Verification Strategy

1. **Unit tests (`apps/agent/tests/test_state.py`, `test_recording.py`):**
   - Verifies topic progression (`Intro → Topic 1..N → WrapUp`), topic boundary logging, and offset calculation (`started_speaking_at - audio_recording_started_at`).
2. **LiveKit Agent turn tests (`apps/agent/tests/test_workflow.py` using `livekit.agents` test harness):**
   - Drives `IntroAgent` → verifies `start_technical_round` handoff to `TechnicalInterviewerAgent`.
   - Drives `TechnicalInterviewerAgent` → verifies `advance_topic` advances state and hands off to `WrapUpAgent` after the final topic.
   - Verifies one off-topic/guard path.
3. **Real agent runtime verification in chat mode (`lk agent debugger`):**
   - Start the real agent process via `lk agent debugger start`, drive a multi-turn conversation via `lk agent debugger say`, inspect actual tool calls, handoffs, logs, and the exported `.local_runs/<session_id>/` output.
4. **Live voice & recording verification (`lk agent console` & `dev`):**
   - User runs a live 2–3 minute mock interview via mic & speakers (`lk agent console apps/agent/src/caliber_agent/server.py`), evaluates Sarvam STT/LLM/TTS responsiveness and nudging feel, and confirms `.local_runs/<session_id>/` contains both a playable centered mono `recording.mp3` and a synced timestamped `session_export.json`.

## Boundaries

- **Always:**
  - Use `uv add` (never hand-pin versions) and verify every LiveKit/Sarvam parameter against the installed SDK + current LiveKit/Sarvam docs.
  - Keep prompts clean, voice-friendly (short spoken turns, no markdown/bullet lists spoken aloud), and separated in `prompts.py`.
  - Wire `STTRealtime` (`saaras:v4`), `sarvam-105b-conversations`, `bulbul:v4-flash` + `tts.prewarm()`, local Silero VAD + pinned `TurnDetector(version="v1-mini")` (so Sarvam's ~15–18s `is_hard_cut` never interrupts long answers), and local-only `RecorderIO` (`record=False`, zero Cloud uploads).
  - Verify changes by actually running the app/agent (not only pytest/ruff).
  - Update `docs/code-map.md` after every slice.
- **Ask first:**
  - Adding non-Sarvam voice/LLM providers or external services.
- **Never:**
  - Add live analytics tools (`record_nudge`, `mark_stuck`) into the voice loop (those belong strictly in Module 4 post-call evaluation).
  - Put PostgreSQL, SQLAlchemy, or web code into `apps/agent`.
  - Commit `.env`, `.local_fixtures/`, or `.local_runs/` recordings.

## Success Criteria

1. `uv sync --all-packages` installs cleanly with latest stable versions resolved by `uv`, and Python verifies `sarvam.STTRealtime`, `sarvam.LLM`, and `sarvam.TTS` imports.
2. `pytest` passes all state, workflow, and recording tests, and `ruff check` passes with zero errors.
3. Running the real agent in chat mode (`lk agent debugger`) completes `Intro → Technical (topics 1..N) → WrapUp` cleanly with real Sarvam LLM responses, valid handoffs, and a verified local export in `.local_runs/<session_id>/`.
4. Running `lk agent console apps/agent/src/caliber_agent/server.py` conducts a natural, realistic English SWE/AI/ML voice interview grounded in the static Resume + JD + sample past-mistake memory.
5. When a session ends, `.local_runs/<session_id>/` contains:
   - A **playable centered mono MP3 (`recording.mp3`)** (both candidate + interviewer voices, raw-copy fallback on decode error)
   - A `session_export.json` with accurate `start_offset_sec` / `end_offset_sec` timestamps for every turn and topic boundary, plus `final_phase` and `completed`.
6. `docs/code-map.md` documents every repository file so you can explain the entire agent end-to-end.

## Out of Scope (Deferred)

- **Shared cross-service contracts package (`packages/caliber-shared`)** → extracted in Module 2 after inspecting real Module 1 session outputs
- **FastAPI backend, PostgreSQL, Redis, `fake-gcs-server`, bucket upload** → `backend-foundation` (Module 2)
- **Dynamic PDF resume upload & `sarvam-105b` plan generation** → `intake-planning` (Module 3)
- **Post-interview rubric report, nudge/stuck counting, ideal answers, DB memory updates** → `evaluation-memory` (Module 4)
- **Next.js + HeroUI + Better Auth web UI** → `interview-room-ui` & `report-ui-deploy` (Modules 5–6)

## Resolved Questions

1. **API keys:** User has `SARVAM_API_KEY` and LiveKit Cloud credentials (`LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`) ready for `.env`.
2. **Fixture & PII safety:** User shared their real Resume (`Fullstack + AI Engineer` target). Because the repository is public for the hackathon, personal PII stays out of git: `apps/agent/src/caliber_agent/fixtures.py` ships a PII-free default Full-Stack + AI Engineer fixture, and automatically prefers a gitignored `.local_fixtures/brief.json` generated from the user's real Resume + JD when present locally.
3. **Runtime verification & dependency resolution:** Every slice with runnable behavior is verified live (using `lk agent debugger` for automated multi-turn chat testing + user `console` voice testing), and package versions are resolved by `uv add` rather than hand-pinned.
