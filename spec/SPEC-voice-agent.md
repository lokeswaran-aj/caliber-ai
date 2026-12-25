# Spec: Voice Agent — V1

- **Module ID:** `voice-agent` (from [capability-map.md](./capability-map.md))
- **Status:** Approved (2026-12-25)

## Objective

Build a working, live English **real-time voice technical interviewer** using **LiveKit Agents (`>=1.9.0,<2`)** and **Sarvam AI** (`saaras:v4` STT, `sarvam-105b-conversations` LLM, `bulbul:v4-flash` TTS) inside the final monorepo layout (`packages/caliber-shared` + `apps/agent`), so we retire voice/LiveKit/recording risks on Day 1 and learn voice-agent architecture and prompting immediately before adding the API, database, and web app.

For this module, the interviewer loads a realistic **static SWE / AI / ML Resume + Job Description + sample past-mistake memory** (shaped into the exact `InterviewPlan` contract that `intake-planning` will dynamically generate later). During the call, the interviewer:
1. Greets the candidate briefly (`IntroAgent`) and hands off into the technical round.
2. Runs a focused technical round (`TechnicalInterviewerAgent`) probing resume projects, JD technical depth, and one remembered past mistake — actively **nudging and pushing** when a candidate gives a vague or incomplete answer, without calling slow analytics tools mid-call.
3. Advances cleanly topic-by-topic via one lightweight flow-control tool (`advance_topic`) backed by code-owned state, then hands off to `WrapUpAgent` to close smoothly.
4. Captures the full **mixed call audio recording** (`RecorderIO`) and a **timestamped transcript + topic-boundary export** (`InterviewCompletionPayload` JSON) on session end, saved locally under `.local_runs/<session_id>/` (ready to swap to GCS + `apps/api` in Module 2 with zero change to the agent's interview logic).

## Tech Stack

- **Python `>=3.12`** managed by **`uv`** workspace at repo root (`packages/caliber-shared`, `apps/agent`)
- **Contracts (`packages/caliber-shared`):** `pydantic>=2.10`
- **Voice Agent (`apps/agent`):**
  - `livekit-agents[sarvam]>=1.9.0,<2` (pinned below 2.0 because 2.0 beta renames `AgentSession` → `VoiceSession`; `>=1.9.0` required for `STTRealtime(model="saaras:v4")` + `keyterms`)
  - `python-dotenv`
  - `pydantic-settings`
- **Dev & Test:** `pytest`, `pytest-asyncio`, `ruff`
- **Sarvam Products Used (3 products live on Day 1!):**
  - **Saaras** (`saaras:v4` via `sarvam.STTRealtime`)
  - **Sarvam 105B** (`sarvam-105b-conversations` via `sarvam.LLM`)
  - **Bulbul** (`bulbul:v4-flash` via `sarvam.TTS`)

## Commands

```bash
# 1. Install Python workspace dependencies
uv sync --all-packages

# 2. Run automated tests (schema validation + agent state/handoff turn tests)
uv run --package caliber-shared pytest packages/caliber-shared/tests -v
uv run --package caliber-agent pytest apps/agent/tests -v

# 3. Lint & format check
uv run ruff check packages/ apps/

# 4. Talk to the interviewer live in your terminal (mic + speakers, no web app needed!)
uv run --package caliber-agent python -m caliber_agent console

# 5. Run the worker connected to LiveKit Cloud (for LiveKit Playground / later Next.js frontend)
uv run --package caliber-agent python -m caliber_agent dev
```

## Project Structure

Only **10 small, readable files** so you can understand every single line:

```
caliber-ai/
├── .gitignore                         # .env, .venv/, __pycache__/, .local_runs/, .local_fixtures/, node_modules/, .next/
├── .env.example                       # LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET, SARVAM_API_KEY, TTS_SPEAKER
├── pyproject.toml                     # uv workspace root + ruff/pytest settings
├── .local_fixtures/                   # Gitignored personal Resume/JD InterviewPlan override (never committed to public repo)
│   └── plan.json                      # Built from your real Resume + JD for realistic local practice
├── docs/
│   └── code-map.md                    # Living feature → file guide (updated every slice)
├── packages/
│   └── caliber-shared/
│       ├── pyproject.toml
│       ├── src/caliber_shared/
│       │   ├── __init__.py
│       │   └── schemas.py             # InterviewPlan, InterviewTopic, MemoryProbe, TranscriptTurn, TopicEvent, CompletionPayload
│       └── tests/
│           └── test_schemas.py
└── apps/
    └── agent/
        ├── pyproject.toml
        ├── src/caliber_agent/
        │   ├── __init__.py
        │   ├── __main__.py            # CLI entrypoint (`python -m caliber_agent console|dev`)
        │   ├── config.py              # Pydantic Settings (Sarvam models, speaker, VAD/endpointing knobs, fixture path)
        │   ├── fixtures.py            # Public PII-free SWE/AI/ML fallback fixture + loader for .local_fixtures/plan.json
        │   ├── state.py               # Code-owned InterviewState (session.userdata): topic index, topic timestamps, phase log
        │   ├── prompts.py             # Clean, inspectable prompt builders for Intro, Technical (per-topic + nudging rubric), WrapUp
        │   ├── agents.py              # IntroAgent, TechnicalInterviewerAgent (advance_topic), WrapUpAgent
        │   ├── recording.py           # SessionReport → timestamped CompletionPayload + local audio/JSON export (.local_runs/)
        │   └── server.py              # AgentServer, Sarvam STT/LLM/TTS wiring, prewarm(), RecorderIO hook, on_session_end
        └── tests/
            ├── test_state.py          # Pure unit tests for InterviewState topic progression & timestamp math
            └── test_workflow.py       # LiveKit AgentSession turn tests (handoffs + advance_topic tool calls)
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

## Testing Strategy

1. **Schema unit tests (`packages/caliber-shared/tests/test_schemas.py`):**
   - Validates `InterviewPlan` and `InterviewCompletionPayload` (valid fixture, missing required fields, negative offsets rejected).
2. **State & timestamp math unit tests (`apps/agent/tests/test_state.py`):**
   - Verifies topic progression (`Intro → Topic 1..N → WrapUp`), topic boundary timestamp logging, and offset calculation (`started_speaking_at - audio_recording_started_at`).
3. **LiveKit Agent turn tests (`apps/agent/tests/test_workflow.py` using `livekit.agents` test harness):**
   - Drives `IntroAgent` → verifies `start_technical_round` handoff to `TechnicalInterviewerAgent`.
   - Drives `TechnicalInterviewerAgent` → verifies `advance_topic` advances state and hands off to `WrapUpAgent` after the final topic.
   - Verifies one failure/guard path (e.g., candidate refuses or goes off-topic without triggering premature crash).
4. **Live audio + recording verification (`python -m caliber_agent console` & `dev`):**
   - You run a live 2–3 minute mock interview via mic & speakers, verify Sarvam STT/LLM/TTS responsiveness and nudging feel, and confirm `.local_runs/<session_id>/` contains both a playable recorded audio file and a JSON file with synced `start_offset_sec` transcript turns.

## Boundaries

- **Always:**
  - Pin `livekit-agents[sarvam]>=1.9.0,<2` and verify every LiveKit/Sarvam parameter against current docs.
  - Keep prompts clean, voice-friendly (short spoken turns, no markdown/bullet lists spoken aloud), and separated in `prompts.py`.
  - Pass `vad=None`, `STTRealtime(model="saaras:v4", stream_type="fast")`, `bulbul:v4-flash` with `linear16` + `tts.prewarm()`.
  - Update `docs/code-map.md` after every slice.
- **Ask first:**
  - Changing the `InterviewPlan` or `InterviewCompletionPayload` contract once locked.
  - Adding non-Sarvam voice/LLM providers or external services.
- **Never:**
  - Add live analytics tools (`record_nudge`, `mark_stuck`) into the voice loop (those belong strictly in Module 4 post-call evaluation).
  - Put PostgreSQL, SQLAlchemy, or web code into `apps/agent`.
  - Commit `.env` or `.local_runs/` recordings.

## Success Criteria

1. `uv sync --all-packages` installs cleanly with zero version conflicts.
2. `pytest` passes all schema, state, and LiveKit workflow tests, and `ruff check` passes with zero errors.
3. Running `uv run --package caliber-agent python -m caliber_agent console` connects to Sarvam (`saaras:v4`, `sarvam-105b-conversations`, `bulbul:v4-flash`) and conducts a natural, realistic SWE/AI/ML technical interview grounded in the static Resume + JD + sample past-mistake memory.
4. The interviewer actively nudges/probes vague answers, progresses smoothly through `Intro → Technical (topics 1..N) → WrapUp` using `advance_topic`, and speaks concisely (natural voice cadence, no spoken markdown).
5. When the session ends, `.local_runs/<session_id>/` contains:
   - A **playable mixed audio file** (both candidate + interviewer voices)
   - A `session_export.json` matching `InterviewCompletionPayload` with accurate `start_offset_sec` / `end_offset_sec` timestamps for every turn and topic boundary.
6. `docs/code-map.md` documents every file in `packages/caliber-shared` and `apps/agent` so you can explain the entire agent end-to-end.

## Out of Scope (Deferred)

- **FastAPI backend, PostgreSQL, Redis, `fake-gcs-server`, bucket upload** → `backend-foundation` (Module 2)
- **Dynamic PDF resume upload & `sarvam-105b` plan generation** → `intake-planning` (Module 3)
- **Post-interview rubric report, nudge/stuck counting, ideal answers, DB memory updates** → `evaluation-memory` (Module 4)
- **Next.js + HeroUI + Better Auth web UI** → `interview-room-ui` & `report-ui-deploy` (Modules 5–6)

## Resolved Questions

1. **API keys:** User has `SARVAM_API_KEY` and LiveKit Cloud credentials (`LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`) ready for `.env`.
2. **Fixture & PII safety:** User shared their real Resume (`Fullstack + AI Engineer` target). Because the repository is public for the hackathon, personal PII stays out of git: `apps/agent/src/caliber_agent/fixtures.py` ships a PII-free default Full-Stack + AI Engineer fixture, and automatically prefers a gitignored `.local_fixtures/plan.json` generated from the user's real Resume + JD when present locally.
