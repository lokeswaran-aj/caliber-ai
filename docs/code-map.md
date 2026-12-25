# Caliber AI — Code Map

Living guide mapping every repository file to its exact responsibility. Updated after every completed slice.

## Root Workspace, Config & Docs

| Path | Responsibility |
| --- | --- |
| [README.md](../README.md) | Project overview, prerequisites, quick-start run/test commands, and doc links |
| [LICENSE](../LICENSE) | MIT license |
| [pyproject.toml](../pyproject.toml) | `uv` workspace root (`members = ["apps/agent"]`), Ruff lint/format rules, and pytest-asyncio + `live` marker config |
| [uv.lock](../uv.lock) | Resolved dependency lockfile managed by `uv` |
| [.env.example](../.env.example) | Template for required Sarvam AI and LiveKit environment variables (real `.env` is gitignored) |
| [.gitignore](../.gitignore) | Excludes secrets (`.env`), personal PII fixtures (`.local_fixtures/`), local session exports (`.local_runs/`, `console-recordings/`), and build caches |
| [skills-lock.json](../skills-lock.json) | Lockfile tracking installed agent skills under `.agents/skills/` |
| [.agents/skills/](../.agents/skills/) | Local engineering workflow and LiveKit/Sarvam skill definitions |
| [docs/intent/caliber-ai.md](./intent/caliber-ai.md) | Confirmed statement of intent, target users, MVP scope, and non-goals |
| [docs/architecture.md](./architecture.md) | Full-stack system architecture (Sarvam models, LiveKit agents, future FastAPI/Postgres/Redis/Next.js modules) |
| [docs/code-map.md](./code-map.md) | This living repository file-to-responsibility guide |
| [spec/capability-map.md](../spec/capability-map.md) | Seven-module vertical roadmap from `voice-agent` (Module 1) through `gcp-deploy` (Module 7) |
| [spec/SPEC-voice-agent.md](../spec/SPEC-voice-agent.md) | Shipped Module 1 specification for the live voice interviewer |
| [spec/SPEC-web-auth-foundation.md](../spec/SPEC-web-auth-foundation.md) | Approved Module 2 specification for the Next.js + Better Auth + FastAPI + Postgres foundation |
| [tasks/plan.md](../tasks/plan.md) | Active execution plan, architecture decisions, risk log, and progress checklist |
| [tasks/todo.md](../tasks/todo.md) | Detailed task breakdown with acceptance criteria and verification commands |

## Module 1 — Voice Agent (`apps/agent`)

| Path | Responsibility |
| --- | --- |
| [apps/agent/pyproject.toml](../apps/agent/pyproject.toml) | `caliber-agent` package metadata and direct dependencies (`livekit-agents[sarvam]`, `av`, `pydantic`, `pydantic-settings`, `python-dotenv`) |
| [apps/agent/src/caliber_agent/\_\_init\_\_.py](../apps/agent/src/caliber_agent/__init__.py) | Package marker docstring for `caliber_agent` |
| [apps/agent/src/caliber_agent/config.py](../apps/agent/src/caliber_agent/config.py) | Loads repo-root `.env` once, caches `WORKSPACE_ROOT`, and exposes `AgentSettings` (`sarvam_api_key`, optional voice override, and resolved local paths) |
| [apps/agent/src/caliber_agent/fixtures.py](../apps/agent/src/caliber_agent/fixtures.py) | `InterviewBrief` / `InterviewTopic` / `MemoryProbe` Pydantic models (`hide_input_in_errors=True`, Sarvam 1..64-char keyterm bounds), PII-free default fixture, and `.local_fixtures/brief.json` loader |
| [apps/agent/src/caliber_agent/state.py](../apps/agent/src/caliber_agent/state.py) | Code-owned `InterviewState` (`session.userdata`): phase machine (`intro` → `technical` → `wrap_up`), topic cursor, elapsed topic budget tracking, and timestamped `TopicEvent` log |
| [apps/agent/src/caliber_agent/prompts.py](../apps/agent/src/caliber_agent/prompts.py) | Clean, voice-first prompt builders for Intro, Technical (active topic + 3-step progressive nudging rubric + exact-title past-mistake probe), and Wrap-Up |
| [apps/agent/src/caliber_agent/agents.py](../apps/agent/src/caliber_agent/agents.py) | Three-phase LiveKit agents (`IntroAgent` with pre-greeting `on_ready` hook, `TechnicalInterviewerAgent` with `on_user_turn_completed` over-budget pacing notice and parallel-call-guarded `advance_topic`, and `WrapUpAgent` with `end_interview`) |
| [apps/agent/src/caliber_agent/recording.py](../apps/agent/src/caliber_agent/recording.py) | Transforms LiveKit `SessionReport` + `InterviewState` events into `.local_runs/<session_id>/session_export.json` (`final_phase`, `completed`, synced turn/event offsets) and downmixes stereo OGG into centered mono `recording.mp3` (48 kHz / 64 kbps via PyAV, with guarded raw-copy fallback) |
| [apps/agent/src/caliber_agent/server.py](../apps/agent/src/caliber_agent/server.py) | LiveKit `AgentServer`, inline Sarvam STT/LLM/TTS + local Silero VAD + pinned `TurnDetector(version="v1-mini")` pipeline, `tts.prewarm()`, local-only `RecorderIO` (`record=False`, zero Cloud uploads), session-close shutdown hook, and non-blocking `on_session_end` export via `asyncio.to_thread` |
| [apps/agent/src/caliber_agent/\_\_main\_\_.py](../apps/agent/src/caliber_agent/__main__.py) | CLI entrypoint for `python -m caliber_agent <console\|dev\|start>` |

## Tests (`apps/agent/tests`)

| Path | Responsibility |
| --- | --- |
| [apps/agent/tests/conftest.py](../apps/agent/tests/conftest.py) | Shared `FakeClock` factory and `sample_brief` pytest fixtures |
| [apps/agent/tests/test_state.py](../apps/agent/tests/test_state.py) | Unit tests for fixture validation (keyterm bounds, error PII hiding), loader fallback, `InterviewState` progression/guards, `AgentSettings`, and `build_voice_session()` wiring |
| [apps/agent/tests/test_workflow.py](../apps/agent/tests/test_workflow.py) | Offline prompt, over-budget pacing, parallel `advance_topic` guard, and `on_ready` ordering tests plus `@pytest.mark.live` `AgentSession` turn tests against `sarvam-105b-conversations` |
| [apps/agent/tests/test_recording.py](../apps/agent/tests/test_recording.py) | Unit tests for offset clamping, multi-turn audio/topic timestamp alignment, stereo-OGG → 48 kHz mono-MP3 downmix, fallback copy error handling, text-mode/empty-audio guards, off-loop export, and local `RecorderIO` teardown |

## Local Gitignored Runtime Folders

| Path | Responsibility |
| --- | --- |
| `.local_fixtures/brief.json` | Optional personal Resume + JD brief override used automatically during local runs (never committed) |
| `.local_runs/<session_id>/` | Exported `session_export.json` + centered mono `recording.mp3` generated automatically by local `RecorderIO` when each session ends |
| `console-recordings/` | Optional raw LiveKit CLI capture folder created only when `--record` is passed to `lk agent console` (ignored by git) |
