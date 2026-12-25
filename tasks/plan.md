# Implementation Plan: Voice Agent (Module 1)

Source spec: [spec/SPEC-voice-agent.md](../spec/SPEC-voice-agent.md)

## Overview

Build Caliber AI's core real-time English voice technical interviewer in `apps/agent` (inside our root `uv` workspace) without premature cross-service schema scaffolding. The interviewer uses LiveKit Agents and Sarvam AI (`saaras:v4` realtime STT, `sarvam-105b-conversations` LLM, `bulbul:v4-flash` TTS), runs a clean 3-phase handoff workflow (`Intro → Technical → WrapUp`) backed by code-owned state, records mixed call audio with exact turn timestamps, and exports real session reports locally to `.local_runs/<session_id>/`. Once live behavior and outputs are verified, Module 2 will extract shared cross-service contracts and wire FastAPI + GCS.

## Architecture Decisions

- **Agent-first, zero premature abstraction:** Root `pyproject.toml` defines a `uv` workspace with `members = ["apps/agent"]` only. No `packages/caliber-shared` until we've run a live session and inspected real LiveKit outputs.
- **Package-manager-resolved versions:** Always add dependencies with `uv add` (never hand-pin versions) and inspect the installed SDK signatures directly.
- **No live analytics tools:** Only flow-control tools (`start_technical_round`, `advance_topic`) exist during the call to protect voice latency. Nudge/stuck counting and ideal-answer grading happen post-call in Module 4.
- **Per-topic dynamic instructions:** `TechnicalInterviewerAgent` refreshes its system prompt via `update_instructions()` on each `advance_topic` call so the LLM sees only the active topic (small context = faster, sharper follow-ups).
- **PII-safe fixture loading:** Committed `fixtures.py` contains a realistic, anonymized Full-Stack + AI Engineer fixture; a gitignored `.local_fixtures/brief.json` (built from your real Resume + JD) overrides it automatically during local runs.
- **Live runtime verification:** Beyond `pytest` and `ruff`, verify the real agent end-to-end in chat mode via `lk agent debugger` before handing off to user voice testing in `console` / `dev` mode.

## Task List

See [tasks/todo.md](./todo.md) for detailed acceptance criteria, verification steps, and file lists.

### Phase 1: Workspace Bootstrap
- [x] Task 1: Bootstrap root `uv` workspace, `.gitignore`, `.env.example`, and `apps/agent` package with latest stable dependencies via `uv add`

### Phase 2: Agent State, Fixtures, and Prompting (The Core Craft)
- [ ] Task 2: Add `apps/agent` config, lightweight `InterviewBrief` model, PII-free public fixture + gitignored `.local_fixtures/brief.json` (from your real Resume + JD), and code-owned `InterviewState` with unit tests
- [ ] Task 3: Write `prompts.py` and 3-phase `agents.py` (`IntroAgent`, `TechnicalInterviewerAgent`, `WrapUpAgent`) with LiveKit workflow turn tests

### Checkpoint: Agent Logic & Prompts Review
- [ ] Walk through `state.py`, `prompts.py`, and `agents.py` together before wiring live audio

### Phase 3: Live Sarvam + LiveKit Runtime, Recording & Real Session Verification
- [ ] Task 4: Implement `recording.py` (SessionReport → timestamped transcript/events JSON + local audio copy) with unit tests
- [ ] Task 5: Wire `server.py` and `__main__.py` (Sarvam STTRealtime/LLM/TTS, `prewarm()`, `RecorderIO`, `on_session_end`), create `docs/code-map.md`, verify live in chat mode via `lk agent debugger`, and hand over for live voice test in `console` / `dev` mode

### Checkpoint: Module 1 Complete
- [ ] All pytest suites and `ruff check` pass
- [ ] `lk agent debugger` multi-turn chat session runs end-to-end with verified tool calls, handoffs, and `.local_runs/` export
- [ ] Live `console` voice session conducts a full Resume+JD+memory technical round and writes playable mixed audio + synced `session_export.json` to `.local_runs/`
- [ ] `docs/code-map.md` maps every file in the repo

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| `RecorderIO` via `session.start(record={"audio": True})` may only activate when LiveKit Cloud Agent Observability is enabled | High | Verify during Task 5 live test; if `audio_recording_path` is `None` locally, attach `RecorderIO` directly to the session's audio I/O so local recording works unconditionally. |
| Installed `livekit-agents` or `livekit-plugins-sarvam` signature differences in latest release | Med | Inspect installed module signatures in Task 1 and verify against `lk docs` / Sarvam docs before writing `server.py`. |
| `sarvam-105b-conversations` tool-calling quirks on handoffs | Med | Keep tool signatures minimal (0–1 string arg), write clear docstrings, and test live with `lk agent debugger` as well as pytest turn tests. |
| Personal PII accidentally committed in fixtures | High | Gitignore `.local_fixtures/` and `.local_runs/` in Task 1 BEFORE generating `.local_fixtures/brief.json`; check `git status` before every commit. |
| Audio silence cutoff while candidate pauses to think | Med | Tune Sarvam VAD silence and endpointing settings and validate during live `console` run. |

## Open Questions

None — all spec questions are resolved. Proceeding slice-by-slice with discuss → build → test → review.
