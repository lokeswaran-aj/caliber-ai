# Caliber AI — Code Map

Living guide mapping each repository file to its exact responsibility. Updated after every completed slice.

## Root Workspace & Docs

| Path | Responsibility |
| --- | --- |
| [pyproject.toml](../pyproject.toml) | `uv` workspace root (`members = ["apps/agent"]`), Ruff lint rules (including first-party `caliber_agent` import sorting), and pytest-asyncio settings |
| [.env.example](../.env.example) | Template for required Sarvam AI and LiveKit environment variables (real `.env` is gitignored) |
| [.gitignore](../.gitignore) | Excludes secrets (`.env`), personal PII fixtures (`.local_fixtures/`), local session exports (`.local_runs/`, `console-recordings/`), and build caches |
| [docs/intent/caliber-ai.md](./intent/caliber-ai.md) | Confirmed statement of intent, target users, MVP scope, and non-goals |
| [docs/architecture.md](./architecture.md) | Full-stack system architecture (Sarvam models, LiveKit agents, future FastAPI/Postgres/Redis/Next.js modules) |
| [spec/capability-map.md](../spec/capability-map.md) | Six-module roadmap from `voice-agent` (Module 1) through `report-ui-deploy` (Module 6) |
| [spec/SPEC-voice-agent.md](../spec/SPEC-voice-agent.md) | Approved Module 1 specification for the live voice interviewer |
| [tasks/plan.md](../tasks/plan.md) | High-level Module 1 execution plan and progress checklist |
| [tasks/todo.md](../tasks/todo.md) | Detailed task breakdown with acceptance criteria and verification commands |

## Module 1 — Voice Agent (`apps/agent`)

| Path | Responsibility |
| --- | --- |
| [apps/agent/pyproject.toml](../apps/agent/pyproject.toml) | `caliber-agent` package metadata and dependencies (`livekit-agents[sarvam]`, `pydantic-settings`, `python-dotenv`) |
| [apps/agent/src/caliber_agent/config.py](../apps/agent/src/caliber_agent/config.py) | `AgentSettings` (`pydantic-settings`) loading API credentials, optional voice override, and workspace-relative paths from `.env` |
| [apps/agent/src/caliber_agent/fixtures.py](../apps/agent/src/caliber_agent/fixtures.py) | `InterviewBrief` / `InterviewTopic` / `MemoryProbe` Pydantic models, PII-free public Full-Stack + AI Engineer fixture, and `.local_fixtures/brief.json` loader |
| [apps/agent/src/caliber_agent/state.py](../apps/agent/src/caliber_agent/state.py) | Code-owned `InterviewState` (`session.userdata`): phase machine (`intro` → `technical` → `wrap_up`), topic cursor, elapsed time tracking, and timestamped `TopicEvent` log |
| [apps/agent/src/caliber_agent/prompts.py](../apps/agent/src/caliber_agent/prompts.py) | Clean, voice-first prompt builders for Intro, Technical (active topic + 3-step progressive nudging rubric + past-mistake probe), and Wrap-Up |
| [apps/agent/src/caliber_agent/agents.py](../apps/agent/src/caliber_agent/agents.py) | Three-phase LiveKit agents (`IntroAgent`, `TechnicalInterviewerAgent`, `WrapUpAgent`) with flow-control tools (`start_technical_round`, `advance_topic`, `end_interview`) |
| [apps/agent/src/caliber_agent/recording.py](../apps/agent/src/caliber_agent/recording.py) | Transforms LiveKit `SessionReport` + `InterviewState` events into `.local_runs/<session_id>/session_export.json` synced to audio `0.0s` and downmixes LiveKit's L/R stereo OGG into centered mono `recording.mp3` via PyAV |
| [apps/agent/src/caliber_agent/server.py](../apps/agent/src/caliber_agent/server.py) | LiveKit `AgentServer`, consolidated Sarvam STT/LLM/TTS + local Silero VAD + `TurnDetector` pipeline config, `tts.prewarm()`, `RoomOptions(delete_room_on_close=True)`, `record={"audio": True}`, and `on_session_end` export hook |
| [apps/agent/src/caliber_agent/__main__.py](../apps/agent/src/caliber_agent/__main__.py) | CLI entrypoint for `python -m caliber_agent <console\|dev\|start>` |

## Tests (`apps/agent/tests`)

| Path | Responsibility |
| --- | --- |
| [apps/agent/tests/test_state.py](../apps/agent/tests/test_state.py) | Unit tests for fixture validation, loader fallback, `InterviewState` progression/guards, `AgentSettings` paths, and `build_voice_session()` model wiring |
| [apps/agent/tests/test_workflow.py](../apps/agent/tests/test_workflow.py) | LiveKit `AgentSession` turn tests against live `sarvam-105b-conversations` verifying Intro handoff, technical probing/nudging, `advance_topic` transitions, off-topic guard, and `WrapUpAgent.end_interview` |
| [apps/agent/tests/test_recording.py](../apps/agent/tests/test_recording.py) | Unit tests for offset clamping, multi-turn audio/topic timestamp alignment, stereo-OGG → centered mono-MP3 downmix (verifying both channels survive), raw fallback, text-mode fallback, and empty audio guards |

## Local Gitignored Runtime Folders

| Path | Responsibility |
| --- | --- |
| `.local_fixtures/brief.json` | Optional personal Resume + JD brief override used automatically during local runs (never committed) |
| `.local_runs/<session_id>/` | Exported `session_export.json` + centered mono `recording.mp3` generated automatically when each session ends |
| `console-recordings/` | Raw LiveKit CLI console capture folder when running `lk agent console --record` (ignored by git) |
