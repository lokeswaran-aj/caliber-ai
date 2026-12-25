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
  - `python-dotenv`
  - `pydantic-settings`
- **Dev & Test (installed via `uv add --dev`):** `pytest`, `pytest-asyncio`, `ruff`
- **Sarvam Products Used (3 products live on Day 1!):**
  - **Saaras** (`saaras:v4` via `sarvam.STTRealtime`)
  - **Sarvam 105B** (`sarvam-105b-conversations` via `sarvam.LLM`)
  - **Bulbul** (`bulbul:v4-flash` via `sarvam.TTS`)

## Commands

```bash
# 1. Sync Python workspace dependencies
uv sync --all-packages

# 2. Run automated tests (state + recording + agent handoff turn tests)
uv run --package caliber-agent pytest apps/agent/tests -v

# 3. Lint check
uv run --package caliber-agent ruff check apps/agent/

# 4. Automated live text/chat testing with LiveKit agent debugger
lk agent debugger start -- uv run --package caliber-agent python -m caliber_agent dev
lk agent debugger say "Hi, I'm ready to get started."

# 5. Talk to the interviewer live in your terminal (mic + speakers, no web app needed!)
uv run --package caliber-agent python -m caliber_agent console

# 6. Run the worker connected to LiveKit Cloud (for LiveKit Playground / later Next.js frontend)
uv run --package caliber-agent python -m caliber_agent dev
```

## Project Structure

Only **~9 small, readable Python files** inside `apps/agent`:

```
caliber-ai/
├── .gitignore                         # .env, .venv/, __pycache__/, .local_runs/, .local_fixtures/, node_modules/, .next/
├── .env.example                       # LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET, SARVAM_API_KEY, SARVAM_TTS_SPEAKER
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
        │   ├── __main__.py            # CLI entrypoint (`python -m caliber_agent console|dev`)
        │   ├── config.py              # Pydantic Settings (Sarvam models, speaker, VAD/endpointing knobs, fixture path)
        │   ├── fixtures.py            # Lightweight InterviewBrief model + PII-free public fixture + .local_fixtures/brief.json loader
        │   ├── state.py               # Code-owned InterviewState (session.userdata): topic index, topic timing, phase/topic log
        │   ├── prompts.py             # Clean, inspectable prompt builders for Intro, Technical (per-topic + nudging rubric), WrapUp
        │   ├── agents.py              # IntroAgent, TechnicalInterviewerAgent (advance_topic), WrapUpAgent
        │   ├── recording.py           # SessionReport → timestamped transcript + topic events JSON + local audio copy (.local_runs/)
        │   └── server.py              # AgentServer, Sarvam STT/LLM/TTS wiring, prewarm(), RecorderIO hook, on_session_end
        └── tests/
            ├── test_state.py          # Pure unit tests for InterviewState topic progression & elapsed timing
            ├── test_workflow.py       # LiveKit AgentSession turn tests (handoffs + advance_topic tool calls)
            └── test_recording.py      # Unit tests for SessionReport offset math & local export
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

    @function_tool()
    async def advance_topic(
        self,
        context: RunContext[InterviewState],
        outcome_summary: str,
    ):
        """Move to the next interview topic once the current topic is sufficiently probed or time is up."""
        state = context.userdata
        has_next = state.advance_topic(outcome_summary)
        if not has_next:
            return WrapUpAgent(state=state, chat_ctx=self.chat_ctx), "All technical topics covered; moving to wrap-up."
        # Refresh instructions with ONLY the new current topic so context stays small
        await self.update_instructions(build_technical_instructions(state))
        return f"Moved to topic {state.current_topic_number}/{state.total_topics}: {state.current_topic.title}"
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
4. **Live voice & recording verification (`python -m caliber_agent console` & `dev`):**
   - User runs a live 2–3 minute mock interview via mic & speakers, evaluates Sarvam STT/LLM/TTS responsiveness and nudging feel, and confirms `.local_runs/<session_id>/` contains both a playable mixed audio file and a synced timestamped JSON export.

## Boundaries

- **Always:**
  - Use `uv add` (never hand-pin versions) and verify every LiveKit/Sarvam parameter against the installed SDK + current LiveKit/Sarvam docs.
  - Keep prompts clean, voice-friendly (short spoken turns, no markdown/bullet lists spoken aloud), and separated in `prompts.py`.
  - Pass `vad=None`, use `STTRealtime` (`saaras:v4`), `sarvam-105b-conversations`, and `bulbul:v4-flash` + `tts.prewarm()`.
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
4. Running `uv run --package caliber-agent python -m caliber_agent console` conducts a natural, realistic English SWE/AI/ML voice interview grounded in the static Resume + JD + sample past-mistake memory.
5. When a session ends, `.local_runs/<session_id>/` contains:
   - A **playable mixed audio file** (both candidate + interviewer voices)
   - A `session_export.json` with accurate `start_offset_sec` / `end_offset_sec` timestamps for every turn and topic boundary.
6. `docs/code-map.md` documents every file in `apps/agent` so you can explain the entire agent end-to-end.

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
