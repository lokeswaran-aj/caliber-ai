# Caliber AI

Real-time English voice technical mock interview platform powered by **LiveKit Agents** and **Sarvam AI** (`saaras:v4` realtime STT, `sarvam-105b-conversations` LLM, and `bulbul:v4-flash` TTS).

## Current Status

- **Module 1 (`voice-agent`) — Complete:** 3-phase voice interviewer (`IntroAgent` → `TechnicalInterviewerAgent` → `WrapUpAgent`) with code-owned state, per-topic dynamic instructions, over-budget pacing reminders, local-only `RecorderIO` audio capture (`record=False`, zero Cloud uploads), centered mono MP3 downmixing (48 kHz / 64 kbps), and audio-synced JSON session exports.

## Quick Start

### Prerequisites

- Python `>=3.12` and [`uv`](https://docs.astral.sh/uv/)
- [LiveKit CLI (`lk`)](https://docs.livekit.io/home/cli/cli-setup/)
- A `SARVAM_API_KEY` (and `LIVEKIT_URL` / `LIVEKIT_API_KEY` / `LIVEKIT_API_SECRET` for `dev` / room mode)

### Setup

```bash
cp .env.example .env
# Fill in SARVAM_API_KEY (and LIVEKIT_* for `dev` mode) in .env
uv sync --all-packages
```

### Run the Voice Interviewer

```bash
# Talk directly in your terminal (mic & speakers; exports recording.mp3 + session_export.json to .local_runs/)
lk agent console apps/agent/src/caliber_agent/server.py

# Run local worker with hot reload against LiveKit Cloud or a self-hosted LiveKit server
lk agent dev apps/agent/src/caliber_agent/server.py
```

*(Pass `--record` to `lk agent console` only if you also want raw LiveKit CLI files saved under `console-recordings/`.)*

### Tests & Linting

```bash
# Fast offline tests (no network calls)
uv run --package caliber-agent pytest apps/agent/tests -m "not live" -v

# Full suite including live Sarvam LLM workflow tests (requires SARVAM_API_KEY)
uv run --package caliber-agent pytest apps/agent/tests -v

# Lint & format check
uv run --package caliber-agent ruff check apps/agent/
uv run --package caliber-agent ruff format --check apps/agent/
```

## Documentation

- [docs/intent/caliber-ai.md](./docs/intent/caliber-ai.md) — Problem statement, MVP scope, and non-goals
- [docs/architecture.md](./docs/architecture.md) — System architecture and voice-AI design decisions
- [docs/code-map.md](./docs/code-map.md) — File-by-file repository map
- [spec/capability-map.md](./spec/capability-map.md) — Seven-module vertical build roadmap
- [spec/SPEC-voice-agent.md](./spec/SPEC-voice-agent.md) — Module 1 (`voice-agent`) specification
- [spec/SPEC-web-auth-foundation.md](./spec/SPEC-web-auth-foundation.md) — Module 2 (`web-auth-foundation`) specification
