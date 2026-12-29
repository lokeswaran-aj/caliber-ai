# Caliber AI

Caliber AI runs live voice mock technical interviews tailored to your resume and target job description. After the call, you get a scored rubric report linked to exact timestamps in your audio recording, a short spoken debrief from your interviewer Sanchita, and Round 2 retakes that target your earlier weak spots.

[Open live app](https://caliber.lokes.dev) | [Watch demo video](https://drive.google.com/file/d/1dz6JP6nOAYywsg19Z0LJ_ngd6wM2prYO/view?usp=sharing) | [Check API health](https://caliber.backend.lokes.dev/health)

## Try it live

1. Open [caliber.lokes.dev](https://caliber.lokes.dev) and sign in with the demo account (or create your own account with any email and password, no verification needed):
   - Email: `sarvamdemo@gmail.com`
   - Password: `sarvamdemo`
2. Pick one of the built-in Sarvam AI sample presets to skip setup, or upload your own resume PDF and paste or upload a job description.
3. Choose a duration (5 minutes is quickest), allow microphone access, and start the call.
4. When the interview ends, open your report to read the rubric score, click any quoted moment to jump straight to that second in the call recording, and listen to Sanchita's spoken debrief.
5. Click Retake (Round 2) to run a follow-up interview that focuses on the gaps from Round 1.

## What it does

### Blind, tailored interview plans

Caliber reads your resume and target job description to build a custom question plan before the call starts. You do not see the questions ahead of time. The plan includes follow-up probes, nudge hints for when you get stuck, and domain terms fed to speech recognition so technical jargon transcribes accurately.

### Live voice interview in the browser

The call runs over WebRTC through LiveKit in a browser room with a mic and speaker check, recording consent, optional live captions, and mid-call device switching. If your connection drops, you have 60 seconds to rejoin while the topic timer stays paused.

### Rubric reports linked to the recording

Caliber grades each completed call from 0 to 100 with a hire verdict (Strong Hire down to No Hire), topic-by-topic rubric feedback, and suggested answers. Every cited quote links directly to its timestamp in the private call recording, so you can replay how you answered at that exact moment.

### Spoken coaching debrief

Right after the report finishes, Sanchita records a coaching summary under a minute long using `bulbul:v4-pro`. You can scrub through it with the keyboard or play it at 1x, 1.25x, or 1.5x speed. Starting the debrief pauses the call recording automatically so the two players never talk over each other.

### Memory across rounds

When you retake an interview for the same role, Caliber carries forward the skill gaps from earlier rounds. Unresolved gaps become targeted follow-up topics in Round 2, and the new report compares your score against the previous round and marks which gaps you closed.

## How it uses Sarvam AI

Every AI step runs on Sarvam AI. Fast streaming models handle the live voice call, while slower reasoning and higher-quality voice models run in the background for planning, grading, and coaching.

| Stage | Sarvam model | What it does |
| --- | --- | --- |
| Document parsing | Sarvam Document AI (`extract`) | Turns uploaded resume and job description PDFs into structured JSON |
| Interview planning | `sarvam-105b` | Extracts job descriptions from URLs or text and writes the blind interview plan, probes, and STT keyterms |
| Live speech-to-text | `saaras:v4` (Realtime via LiveKit) | Transcribes Indian English (`en-IN`) live with domain keyterm boosting and barge-in |
| Live interviewer | `sarvam-105b-conversations` (via LiveKit) | Guides the call through intro, technical questions with adaptive nudges, candidate Q&A, and wrap-up |
| Live voice | `bulbul:v4-flash` (WebSocket TTS) | Streams Sanchita's voice (`sanchita_en_social`) in Indian English with low response lag |
| Report and memory | `deepseekv4.1-flash-1214` (via Sarvam API) | Scores transcripts against the rubric, links quotes to audio timestamps, updates cross-round memory, and writes debrief lines |
| Spoken debrief | `bulbul:v4-pro` (REST TTS) | Generates Sanchita's post-interview audio debrief using inline expression tags (`<happy>`, `<confused>`, `[SIGH]`) |

## Architecture

![Caliber AI System Architecture](./docs/architecture.jpg)

See [docs/architecture.md](./docs/architecture.md) for service boundaries, data flow, and design decisions.

## Run locally

Requires Python 3.12+ with [uv](https://docs.astral.sh/uv/), Node.js 24+ with [pnpm](https://pnpm.io/), Docker Desktop, [LiveKit CLI (`lk`)](https://docs.livekit.io/home/cli/cli-setup/), and API keys for Sarvam AI, LiveKit, and Firecrawl.

First-time setup:

```bash
cp .env.example .env # fill in SARVAM_API_KEY, FIRECRAWL_API_KEY, LIVEKIT_*, BETTER_AUTH_SECRET, INTERNAL_API_SECRET
uv sync --all-packages && pnpm install
docker compose up -d --wait postgres redis fake-gcs-server
pnpm --filter web exec better-auth migrate --yes
uv run --package caliber-api alembic -c apps/api/alembic.ini upgrade head
```

Then start the four processes in separate terminals:

```bash
uv run --directory apps/api fastapi dev                                 # API on :8000
uv run --package caliber-api arq caliber_api.worker.WorkerSettings      # Background worker
pnpm --filter web dev                                                   # Web app on :3000
lk agent dev --deployment local apps/agent/src/caliber_agent/server.py  # Voice agent
```

## Production setup

The live app at [caliber.lokes.dev](https://caliber.lokes.dev) runs on GCP (`asia-south1`) using Terraform (`infra/terraform/`) and Cloud Build.

| Component | GCP service | Notes |
| --- | --- | --- |
| Web (`apps/web`) and API (`apps/api`) | Cloud Run v2 + External HTTPS Load Balancer | Google-managed TLS for `caliber.lokes.dev` and `caliber.backend.lokes.dev` |
| Background worker (`caliber-hackathon-worker`) | Cloud Run v2 Worker Pool | Runs ARQ jobs and the 5-minute stale-job reaper |
| Live voice agent (`apps/agent`) | Compute Engine VM (Container-Optimized OS) | Outbound LiveKit Cloud connection with 10-minute graceful call drain |
| Database, queue, and storage | Cloud SQL (PostgreSQL 16), Memorystore Redis, GCS | Private bucket with 90-day lifecycle cleanup for `recordings/` and `debriefs/` |

Deployment steps and scripts live in [docs/deployment.md](./docs/deployment.md).

## More docs

- [docs/architecture.md](./docs/architecture.md): system architecture and design decisions
- [docs/deployment.md](./docs/deployment.md): GCP Terraform deployment and operations runbook
- [docs/code-map.md](./docs/code-map.md): file-by-file repository map
