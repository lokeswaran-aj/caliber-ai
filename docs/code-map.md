# Caliber AI — Code Map

Living guide mapping every repository file to its exact responsibility. Updated after every completed slice.

## Root Workspace, Config & Docs

| Path | Responsibility |
| --- | --- |
| [README.md](../README.md) | Project overview, prerequisites, quick-start run/test commands across `apps/agent`, `apps/api`, and `apps/web`, and doc links |
| [LICENSE](../LICENSE) | MIT license |
| [pyproject.toml](../pyproject.toml) | `uv` workspace root (`members = ["apps/agent", "apps/api"]`), Ruff lint/format rules, and pytest-asyncio + `live` marker config |
| [uv.lock](../uv.lock) | Resolved Python dependency lockfile managed by `uv` |
| [package.json](../package.json) | Root `pnpm` workspace metadata (`packageManager: pnpm@12.29.0`, `engines.node >=24`) |
| [pnpm-workspace.yaml](../pnpm-workspace.yaml) | Root `pnpm` workspace definition (`apps/*`) and pnpm 12 `allowBuilds` policy |
| [pnpm-lock.yaml](../pnpm-lock.yaml) | Resolved JavaScript dependency lockfile managed by `pnpm` |
| [docker-compose.yml](../docker-compose.yml) | Local `postgres:16-alpine` service bound to `127.0.0.1:5432` with `pg_isready` healthcheck and persistent volume |
| [.env.example](../.env.example) | Template for Sarvam AI, LiveKit, PostgreSQL, Better Auth, Next.js, and FastAPI environment variables (real `.env` is gitignored) |
| [.gitignore](../.gitignore) | Excludes secrets (`.env`), personal PII fixtures (`.local_fixtures/`), local session exports (`.local_runs/`, `console-recordings/`), Next.js generated files (`next-env.d.ts`, `*.tsbuildinfo`), and build caches |
| [skills-lock.json](../skills-lock.json) | Lockfile tracking installed agent skills under `.agents/skills/` |
| [.agents/skills/](../.agents/skills/) | Local engineering workflow and LiveKit/Sarvam skill definitions |
| [docs/intent/caliber-ai.md](./intent/caliber-ai.md) | Confirmed statement of intent, target users, MVP scope, and non-goals |
| [docs/architecture.md](./architecture.md) | Full-stack system architecture (Sarvam models, LiveKit agents, Better Auth + FastAPI + Postgres foundation, and upcoming modules) |
| [docs/deployment.md](./deployment.md) | Agent-ready GCP deployment, remote GCS state, custom domains/DNS, secret rotation, verification, and teardown runbook |
| [docs/code-map.md](./code-map.md) | This living repository file-to-responsibility guide |
| [spec/capability-map.md](../spec/capability-map.md) | Seven-module vertical roadmap from `voice-agent` (Module 1) through `gcp-deploy` (Module 7) |
| [spec/SPEC-voice-agent.md](../spec/SPEC-voice-agent.md) | Shipped Module 1 specification for the live voice interviewer |
| [spec/SPEC-web-auth-foundation.md](../spec/SPEC-web-auth-foundation.md) | Shipped Module 2 specification for the Next.js + Better Auth + FastAPI + Postgres foundation |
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

### Voice Agent Tests (`apps/agent/tests`)

| Path | Responsibility |
| --- | --- |
| [apps/agent/tests/conftest.py](../apps/agent/tests/conftest.py) | Shared `FakeClock` factory and `sample_brief` pytest fixtures |
| [apps/agent/tests/test_state.py](../apps/agent/tests/test_state.py) | Unit tests for fixture validation (keyterm bounds, error PII hiding), loader fallback, `InterviewState` progression/guards, `AgentSettings`, and `build_voice_session()` wiring |
| [apps/agent/tests/test_workflow.py](../apps/agent/tests/test_workflow.py) | Offline prompt, over-budget pacing, parallel `advance_topic` guard, and `on_ready` ordering tests plus `@pytest.mark.live` `AgentSession` turn tests against `sarvam-105b-conversations` |
| [apps/agent/tests/test_recording.py](../apps/agent/tests/test_recording.py) | Unit tests for offset clamping, multi-turn audio/topic timestamp alignment, stereo-OGG → 48 kHz mono-MP3 downmix, fallback copy error handling, text-mode/empty-audio guards, off-loop export, and local `RecorderIO` teardown |

## Module 2 — Backend API (`apps/api`)

| Path | Responsibility |
| --- | --- |
| [apps/api/pyproject.toml](../apps/api/pyproject.toml) | `caliber-api` package metadata, FastAPI CLI entrypoint (`caliber_api.main:app`), and dependencies (`fastapi[standard]`, `sqlalchemy[asyncio]`, `psycopg[binary]`, `alembic`, `pyjwt[crypto]`, `pydantic-settings`) |
| [apps/api/alembic.ini](../apps/api/alembic.ini) | Alembic configuration (`script_location = %(here)s/alembic`; database URL injected in `env.py`) |
| [apps/api/alembic/env.py](../apps/api/alembic/env.py) | Sync Alembic runner using `get_settings().sqlalchemy_database_url` and Better Auth `include_name`/`include_object` exclusion filters |
| [apps/api/alembic/script.py.mako](../apps/api/alembic/script.py.mako) | Revision template used by `alembic revision` |
| [apps/api/alembic/versions/531bb5a6a10b\_initial\_baseline.py](../apps/api/alembic/versions/531bb5a6a10b_initial_baseline.py) | Empty initial Alembic baseline revision (`alembic_version` stamp; zero premature domain tables) |
| [apps/api/src/caliber\_api/\_\_init\_\_.py](../apps/api/src/caliber_api/__init__.py) | Package marker for `caliber_api` |
| [apps/api/src/caliber\_api/config.py](../apps/api/src/caliber_api/config.py) | `ApiSettings` reading repo-root `.env` (`env_ignore_empty=True`), normalizing `DATABASE_URL` to `postgresql+psycopg://`, stripping auth URL trailing slashes, and comma-splitting `API_CORS_ORIGINS` |
| [apps/api/src/caliber\_api/db.py](../apps/api/src/caliber_api/db.py) | Async SQLAlchemy engine/session factory (`connect_timeout`), declarative `Base`, `BETTER_AUTH_TABLES`, and importable table-level `alembic_include_name` / `alembic_include_object` guards |
| [apps/api/src/caliber\_api/errors.py](../apps/api/src/caliber_api/errors.py) | Uniform `{ "error": { "code", "message", "details?" } }` exception handlers (`HTTPStatus`-mapped `HTTPException`, sanitized `RequestValidationError` omitting raw `input`/`ctx`) and inner ASGI `ErrorEnvelopeMiddleware` preserving CORS headers on 500s |
| [apps/api/src/caliber\_api/auth.py](../apps/api/src/caliber_api/auth.py) | Stateless Better Auth `EdDSA` JWKS verifier (`AuthenticatedUser`, `CurrentUserDep`, sync threadpool `get_current_user` using `PyJWKClient(timeout=5, lifespan=300)`, mapping JWKS connection/empty-set/JSON faults to `503` and JWT errors to `401`) |
| [apps/api/src/caliber\_api/routes/\_\_init\_\_.py](../apps/api/src/caliber_api/routes/__init__.py) | Route subpackage marker |
| [apps/api/src/caliber\_api/routes/health.py](../apps/api/src/caliber_api/routes/health.py) | Unauthenticated `GET /health` checking live Postgres connectivity via `SELECT 1` (`200` ok / `503` degraded) |
| [apps/api/src/caliber\_api/routes/me.py](../apps/api/src/caliber_api/routes/me.py) | Protected `GET /api/me` returning the verified `AuthenticatedUser` (`{ "user_id", "email", "name" }`) directly |
| [apps/api/src/caliber\_api/main.py](../apps/api/src/caliber_api/main.py) | Module-level `app = FastAPI(...)` wiring DB lifespan (`session_factory` + engine disposal), `ErrorEnvelopeMiddleware` inside `CORSMiddleware`, exception handlers, and routers |

### Backend API Tests (`apps/api/tests`)

| Path | Responsibility |
| --- | --- |
| [apps/api/tests/conftest.py](../apps/api/tests/conftest.py) | Shared `FakeDbSession` double and ASGI `httpx.AsyncClient` fixture (`api_client`) |
| [apps/api/tests/test\_health.py](../apps/api/tests/test_health.py) | Tests for `ApiSettings` parsing, `GET /health` (200 ok, 503 DB failure), 404/500/422 sanitized JSON error envelopes, CORS preflight (`OPTIONS /api/me`), CORS headers on 500s, and `lifespan` engine lifecycle |
| [apps/api/tests/test\_alembic.py](../apps/api/tests/test_alembic.py) | Direct unit tests for `alembic_include_name` and `alembic_include_object` excluding Better Auth tables while permitting app tables and FK references |
| [apps/api/tests/test\_auth.py](../apps/api/tests/test_auth.py) | Ephemeral Ed25519 keypair + JWT/JWKS helpers and end-to-end tests for `GET /api/me` (valid token, missing/malformed header, expired, bad signature, bad alg, wrong `iss`/`aud`, missing `exp`/`sub`/`iss`/`aud`, unknown `kid`, and `503` on JWKS connection failure, empty keyset, or non-JSON response) |

## Module 2 — Web App (`apps/web`)

| Path | Responsibility |
| --- | --- |
| [apps/web/package.json](../apps/web/package.json) | Next.js 16, React 19, Tailwind CSS v4, HeroUI v3 (`@heroui/react`, `@heroui/styles`), Better Auth (`better-auth`, `-D auth` CLI), `pg`, `axios`, `@tanstack/react-query`, `react-hook-form`, `zod`, `@hookform/resolvers`, `@types/node@^24`, and `engines.node >=24` |
| [apps/web/next.config.ts](../apps/web/next.config.ts) | Imports `load-root-env` first, disables `X-Powered-By`, sets baseline security headers, and configures `@tailwindcss/turbopack` |
| [apps/web/tsconfig.json](../apps/web/tsconfig.json) | TypeScript compiler config (`@/*` → `./src/*`) |
| [apps/web/eslint.config.mjs](../apps/web/eslint.config.mjs) | Flat ESLint config using `eslint-config-next/core-web-vitals` and `typescript` |
| [apps/web/.gitignore](../apps/web/.gitignore) | Package-local Next.js ignore patterns |
| [apps/web/AGENTS.md](../apps/web/AGENTS.md) | Next.js 16 generated local docs pointer |
| [apps/web/src/lib/load-root-env.ts](../apps/web/src/lib/load-root-env.ts) | Loads shared repo-root `.env` via Node 24 `process.loadEnvFile()` without overriding existing env vars |
| [apps/web/src/lib/auth.ts](../apps/web/src/lib/auth.ts) | Better Auth server instance (`pg.Pool` singleton with fail-fast `DATABASE_URL` check and `pool.on("error")`, `emailAndPassword`, `jwt()` EdDSA plugin, `nextCookies()` last) |
| [apps/web/src/lib/session.ts](../apps/web/src/lib/session.ts) | Shared server-side `getSession()` helper calling `auth.api.getSession({ headers: await headers() })` |
| [apps/web/src/lib/auth-client.ts](../apps/web/src/lib/auth-client.ts) | Browser Better Auth client configured with `jwtClient()` for sign-in, sign-up, sign-out, and `/api/auth/token` |
| [apps/web/src/lib/api-client.ts](../apps/web/src/lib/api-client.ts) | Axios API client (`apiClient`) with request interceptor attaching Better Auth Bearer JWTs, structured error formatting, and `fetchCurrentUser` (`GET /api/me`) |
| [apps/web/src/app/api/auth/\[...all\]/route.ts](../apps/web/src/app/api/auth/[...all]/route.ts) | Next.js App Router catch-all handler mounting Better Auth (`toNextJsHandler(auth)`) including `/api/auth/jwks` and `/api/auth/token` |
| [apps/web/src/app/globals.css](../apps/web/src/app/globals.css) | Tailwind CSS v4 import strictly preceding `@heroui/styles` and Geist font theme tokens |
| [apps/web/src/app/providers.tsx](../apps/web/src/app/providers.tsx) | Client `QueryClientProvider` wrapper for TanStack Query across the App Router |
| [apps/web/src/app/layout.tsx](../apps/web/src/app/layout.tsx) | Root layout loading `Geist` / `Geist_Mono`, Caliber AI metadata, HeroUI semantic canvas classes, and `<Providers>` |
| [apps/web/src/app/error.tsx](../apps/web/src/app/error.tsx) | Root App Router error boundary displaying a clean retry UI when a database or server outage occurs |
| [apps/web/src/app/favicon.ico](../apps/web/src/app/favicon.ico) | Web app favicon |
| [apps/web/src/app/page.tsx](../apps/web/src/app/page.tsx) | Static server-rendered landing page presenting the interview studio overview and Sign In / Create Account CTAs |
| [apps/web/src/components/brand-mark.tsx](../apps/web/src/components/brand-mark.tsx) | Shared Caliber AI logo mark and wordmark link |
| [apps/web/src/components/auth-shell.tsx](../apps/web/src/components/auth-shell.tsx) | Shared Server Component HeroUI `Card` container and header layout for `/sign-in` and `/sign-up` |
| [apps/web/src/app/sign-in/page.tsx](../apps/web/src/app/sign-in/page.tsx) | Server-guarded `/sign-in` page (redirects authenticated users to `/dashboard`) |
| [apps/web/src/app/sign-in/sign-in-form.tsx](../apps/web/src/app/sign-in/sign-in-form.tsx) | Client email + password sign-in form using React Hook Form, Zod (`zodResolver`), and HeroUI v3 `Form` (`method="post"`), `TextField`, `Button`, and `Alert` |
| [apps/web/src/app/sign-up/page.tsx](../apps/web/src/app/sign-up/page.tsx) | Server-guarded `/sign-up` page (redirects authenticated users to `/dashboard`) |
| [apps/web/src/app/sign-up/sign-up-form.tsx](../apps/web/src/app/sign-up/sign-up-form.tsx) | Client registration form (name, email, min-8-char password) using React Hook Form, Zod, and HeroUI v3 wired to `authClient.signUp.email` |
| [apps/web/src/app/dashboard/page.tsx](../apps/web/src/app/dashboard/page.tsx) | Server Component dashboard verifying session via `getSession()`, rendering workspace status, account profile, and pipeline cards |
| [apps/web/src/app/dashboard/sign-out-button.tsx](../apps/web/src/app/dashboard/sign-out-button.tsx) | Client Sign Out control calling `authClient.signOut()`, clearing TanStack Query cache, and redirecting to `/sign-in` |
| [apps/web/src/app/dashboard/backend-verification-card.tsx](../apps/web/src/app/dashboard/backend-verification-card.tsx) | Client card fetching `GET /api/me` via TanStack Query (`useQuery`) and Axios, rendering loading skeleton, connected status, or retryable error state |

## GCP Deployment & Containers (`infra/` + Dockerfiles)

| Path | Responsibility |
| --- | --- |
| [.dockerignore](../.dockerignore) | Keeps Docker build contexts minimal and excludes `.env*`, `.local_*`, build caches, tests, and Terraform state (`.gitignore` controls Cloud Build source uploads) |
| [apps/web/Dockerfile](../apps/web/Dockerfile) | Multi-stage `node:24-slim` + `pnpm@12.29.0` Dockerfile with `migrate` target (Better Auth schema migrations) and standalone `runner` target (Next.js production server on port 8080) |
| [apps/api/Dockerfile](../apps/api/Dockerfile) | Multi-stage `uv` + `python:3.13-slim-bookworm` Dockerfile serving FastAPI via `uvicorn` (and reused by the Alembic migration Cloud Run Job) |
| [apps/agent/Dockerfile](../apps/agent/Dockerfile) | Multi-stage `uv` + `python:3.13-slim-bookworm` Dockerfile pre-running `livekit.agents download-files`, exposing port 8081 health check, and launching `python -m caliber_agent start` as PID 1 |
| [infra/cloudbuild/build-images.yaml](../infra/cloudbuild/build-images.yaml) | Parallel Cloud Build pipeline building and pushing `linux/amd64` images for `api`, `agent`, `web-migrate`, and `web` to Artifact Registry |
| [infra/terraform/versions.tf](../infra/terraform/versions.tf) | Terraform `>= 1.9`, GCS remote state backend, and `hashicorp/google` (`~> 6.0`) / `hashicorp/random` (`~> 3.6`) provider config |
| [infra/terraform/variables.tf](../infra/terraform/variables.tf) | Environment, sizing, custom domain (`web_domain`, `api_domain`), image tag, and bootstrap input variables |
| [infra/terraform/locals.tf](../infra/terraform/locals.tf) | Resource naming prefix, common labels, custom/fallback Cloud Run URLs, CORS origins, and Artifact Registry image URIs |
| [infra/terraform/apis.tf](../infra/terraform/apis.tf) | Enables required GCP APIs with `disable_on_destroy = false` so shared projects stay untouched on teardown |
| [infra/terraform/artifact_registry.tf](../infra/terraform/artifact_registry.tf) | Regional Docker Artifact Registry repository with retention cleanup policies |
| [infra/terraform/database.tf](../infra/terraform/database.tf) | Cloud SQL PostgreSQL 16 instance (random name suffix for fast destroy/recreate, zero public authorized IPs), `caliber_ai` database, and `caliber` user |
| [infra/terraform/secrets.tf](../infra/terraform/secrets.tf) | Terraform-managed internal secrets (`database-url`, `better-auth-secret`) and external provider secret shells (`sarvam-api-key`, `livekit-*`) |
| [infra/terraform/iam.tf](../infra/terraform/iam.tf) | Dedicated least-privilege Service Accounts (`web`, `api`, `agent`) and scoped Cloud SQL, Artifact Registry, Logging, and Secret Manager IAM bindings |
| [infra/terraform/cloud_run.tf](../infra/terraform/cloud_run.tf) | Cloud Run v2 services (`web`, `api`), `migrate-auth`/`migrate-api` Cloud Run Jobs, and Global External Application LB + Serverless NEGs + Google-managed SSL cert for custom domains |
| [infra/terraform/agent_vm.tf](../infra/terraform/agent_vm.tf) | Compute Engine `n2-standard-2` VM on Container-Optimized OS running `apps/agent` with clean rollout triggers |
| [infra/terraform/templates/agent-cloud-init.yaml.tftpl](../infra/terraform/templates/agent-cloud-init.yaml.tftpl) | COS `cloud-config` bootstrapping `caliber-agent.service` (pulls image via metadata OAuth token, loads Secret Manager env into tmpfs `/run`, streams to Cloud Logging, 10-min graceful drain) |
| [infra/terraform/outputs.tf](../infra/terraform/outputs.tf) | Exposes primary/fallback URLs, Global LB static IP & SSL cert name, Artifact Registry path, Cloud SQL connection name, migration jobs, agent VM details, and external secret IDs |
| [infra/terraform/environments/hackathon.tfvars](../infra/terraform/environments/hackathon.tfvars) | Non-secret environment defaults for `hackathon` (`project_id`, `region`, `zone`, `web_domain`, `api_domain`), auto-loaded by `deploy.sh` and `destroy.sh` |
| [infra/terraform/terraform.tfvars.example](../infra/terraform/terraform.tfvars.example) | Example variable overrides file (`terraform.tfvars` is gitignored) |
| [infra/scripts/deploy.sh](../infra/scripts/deploy.sh) | One-command GCS state init, bootstrap, secret check, parallel Cloud Build, Terraform apply, and ordered DB migrations (`migrate-auth` → `migrate-api`) |
| [infra/scripts/destroy.sh](../infra/scripts/destroy.sh) | One-command remote-state Terraform teardown for an isolated environment |

## Local Gitignored Runtime Folders

| Path | Responsibility |
| --- | --- |
| `.local_fixtures/brief.json` | Optional personal Resume + JD brief override used automatically during local voice runs (never committed) |
| `.local_runs/<session_id>/` | Exported `session_export.json` + centered mono `recording.mp3` generated automatically by local `RecorderIO` when each voice session ends |
| `console-recordings/` | Optional raw LiveKit CLI capture folder created only when `--record` is passed to `lk agent console` (ignored by git) |
