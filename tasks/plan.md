# Implementation Plan: Web App, Auth & Database Foundation (Module 2)

Source spec: [spec/SPEC-web-auth-foundation.md](../spec/SPEC-web-auth-foundation.md)  
Previous module: Module 1 (`voice-agent`) shipped & pushed at `404959d`.

## Overview

Stand up Caliber AI's authenticated full-stack vertical foundation connecting Next.js (`apps/web`), Better Auth (email + password + EdDSA JWT/JWKS on PostgreSQL), and FastAPI (`apps/api` with async SQLAlchemy, Alembic, and stateless JWKS verification) over a single local Docker PostgreSQL database. Per our strict just-in-time rule, zero future domain tables (`resumes`, `interviews`, `transcript_turns`, `interview_events`, `interview_reports`, `user_memories`), zero `fake-gcs-server`, zero `redis`/ARQ, and zero `apps/agent` changes are introduced in this module.

## Architecture Decisions

- **Single shared `DATABASE_URL`:** Both `apps/web` (`pg.Pool`) and `apps/api` (SQLAlchemy + Alembic) read the same standard `postgresql://...` `DATABASE_URL` from repo-root `.env` (or container env in prod). `apps/api/src/caliber_api/config.py` normalizes `postgresql://` → `postgresql+psycopg://` internally so one `psycopg[binary]` driver serves both async FastAPI (`create_async_engine` with `connect_timeout`) and sync Alembic (`create_engine` passing URL in code, not `.ini`).
- **Single repo-root `.env` for local dev:** `apps/web/src/lib/load-root-env.ts` calls Node's `process.loadEnvFile()` guarded by `existsSync` (non-overriding) and is imported first in both `next.config.ts` (so `NEXT_PUBLIC_API_URL` reaches the client bundle) and `src/lib/auth.ts` (so the `better-auth` CLI reads `DATABASE_URL` and `BETTER_AUTH_SECRET`). `auth.ts` omits `import "server-only"` so the CLI can execute it. `apps/api` reads repo-root `.env` natively via `pydantic-settings` (`env_ignore_empty=True`), with no `python-dotenv`.
- **Stateless `EdDSA` JWKS verification:** Better Auth's `jwt()` plugin signs tokens with `EdDSA` (`Ed25519`, `iss`/`aud` = origin with no trailing slash) and exposes `/api/auth/jwks`. FastAPI stores URLs as `str` with `.rstrip("/")` and parses `API_CORS_ORIGINS` with `Annotated[list[str], NoDecode]`. `get_current_user` is a plain `def` (threadpool-executed, non-blocking) using `PyJWKClient(jwks_url, timeout=5, lifespan=300)` (no unbounded `cache_keys=True`), requiring `["exp", "iss", "aud", "sub"]`, mapping `(PyJWKClientConnectionError, PyJWKSetError, json.JSONDecodeError)` → `503` and `PyJWTError` → `401`.
- **Strict DB ownership & Module 3-safe Alembic guard:** Better Auth (`auth` devDependency CLI) owns `user`, `session`, `account`, `verification`, and `jwks` (`user.id` is `text`). `caliber_api/db.py` defines `BETTER_AUTH_TABLES`, `alembic_include_name`, and `alembic_include_object`, imported by both `alembic/env.py` and `test_alembic.py`.
- **CORS-safe consistent error envelopes:** Starlette `HTTPException` and `RequestValidationError` handlers + an inner middleware converting unhandled 500s to `{ "error": { "code", "message" } }` added *before* `CORSMiddleware` so CORS headers are always attached even on 500 responses.
- **Official HeroUI v3 + Tailwind v4 + pnpm 12 workspace:** Scaffold Next.js with `--skip-install`, remove any nested `apps/web/pnpm-workspace.yaml`, place `allowBuilds` in root `pnpm-workspace.yaml` and `packageManager` in root `package.json`, import `@import "tailwindcss";` before `@import "@heroui/styles";`, and use `next/link` for client navigation.
- **Secure server-side dashboard guard:** `dashboard/page.tsx` calls `auth.api.getSession({ headers: await headers() })` and `redirect("/sign-in")` directly on the server (never a cookie-only proxy check).

## Dependency Order & Task List

See [tasks/todo.md](./todo.md) for detailed acceptance criteria, verification commands, and file lists.

### Phase 1: Infrastructure & Workspace Setup
- [x] Task 1: Add Docker PostgreSQL (`127.0.0.1:5432`), root `pnpm` workspace (`allowBuilds` + `packageManager`), `.gitignore` Next.js entries, and append local env vars to `.env.example` / `.env`

### Phase 2: FastAPI Backend, Database & JWKS Verification (`apps/api`)
- [x] Task 2a: Bootstrap `apps/api` package in `uv` workspace (`fastapi[standard]`, `sqlalchemy[asyncio]`, `psycopg[binary]`, `pydantic-settings`), `config.py`, `db.py`, CORS-safe `errors.py`, `GET /health`, and `test_health.py`
- [x] Task 2b: Add `alembic` (sync template, `script_location = %(here)s/alembic`), `BETTER_AUTH_TABLES` `include_name` + `include_object` guards in `db.py`, initial empty baseline migration, and `test_alembic.py`
- [x] Task 3: Add `pyjwt[crypto]`, Better Auth `EdDSA` JWKS verifier (`auth.py`), protected `GET /api/me`, and full Ed25519 token tests (`test_auth.py`)

### Checkpoint: Backend Foundation Verified
- [x] Postgres container healthy, Alembic `upgrade head` succeeds cleanly
- [x] `apps/api` pytest (`test_health`, `test_alembic`, `test_auth`), `ruff check`, `ruff format --check`, and `apps/agent` offline tests all pass

### Phase 3: Next.js Web App, HeroUI v3 & Better Auth (`apps/web`)
- [x] Task 4: Scaffold `apps/web` (Next.js App Router, Tailwind v4, HeroUI v3, `typecheck` script), wire `load-root-env.ts` + Better Auth (`pg.Pool`, `emailAndPassword`, `jwt()`, `nextCookies()`, `-D auth` CLI), run Better Auth DB migrate + `alembic check`, and prove real `/api/auth/token` → FastAPI `/api/me` `200 OK` round-trip via curl
- [x] Task 5: Build Auth & Dashboard UI (`/`, `/sign-in`, `/sign-up`, `api-client.ts`, server-guarded `/dashboard` calling FastAPI `GET /api/me` via Better Auth JWT, Sign Out)

### Checkpoint: Full-Stack Static & Build Checks
- [x] `pnpm --filter web typecheck`, `lint`, and `build` pass with zero errors
- [x] Better Auth 5 tables + `alembic_version` exist in Postgres with zero Alembic autogenerate drift

### Phase 4: Live End-to-End Verification & Docs
- [x] Task 6: Run live full-stack browser verification (`Sign Up → /dashboard → FastAPI /api/me 200 OK → Sign Out → redirect → Sign In`) and update `docs/code-map.md` & `README.md`

### Checkpoint: Module 2 (`web-auth-foundation`) Complete
- [x] All API tests, Agent offline tests, lint/format checks, and Next.js build pass
- [x] Live browser E2E flow verified with zero console or CORS errors
- [x] Clean atomic commits ready for review/push

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Better Auth `jwt()` defaults to `EdDSA` (`Ed25519`), not `RS256`, and signs `iss`/`aud` without trailing slash | High | Use `pyjwt[crypto]` with `algorithms=["EdDSA"]`, `str.rstrip("/")` URLs, `options={"require": ["exp", "iss", "aud", "sub"]}`, unit tests stubbing `PyJWKClient.fetch_data`, and a live curl token check in Task 4. |
| `PyJWKClient` uses blocking `urllib` and raises non-`InvalidTokenError` exceptions | High | Define `get_current_user` as plain `def` (FastAPI threadpool), set `timeout=5`, drop unbounded `cache_keys=True`, and map `(PyJWKClientConnectionError, PyJWKSetError, json.JSONDecodeError)` → `503` and `PyJWTError` → `401`. |
| Alembic autogenerate drops or recreates Better Auth tables (now or in Module 3 with FKs) | High | Define `BETTER_AUTH_TABLES`, `alembic_include_name`, and `alembic_include_object` in `caliber_api/db.py`, test both directly in `test_alembic.py`, and run `alembic check` after Better Auth migrate in Task 4. |
| Unhandled FastAPI 500s surface as browser CORS errors | Med | Convert unhandled exceptions to JSON envelope in a middleware added before `CORSMiddleware`, and verify in `test_health.py` with an `Origin` header. |
| `create-next-app` creates nested `pnpm-workspace.yaml` / pnpm 12 fails with `ERR_PNPM_IGNORED_BUILDS` | Med | Scaffold with `--skip-install`, delete nested workspace file, declare `allowBuilds` at root `pnpm-workspace.yaml` and `packageManager` at root `package.json`. |
| Next.js `next dev` / `better-auth` CLI missing repo-root `.env` | Med | Use Node's `process.loadEnvFile()` in `src/lib/load-root-env.ts` imported first by both `next.config.ts` and `src/lib/auth.ts` (without `import "server-only"`). |
| `better-auth` package ships no CLI binary | High | Install `auth` as a devDependency in `apps/web` (`pnpm --filter web add -D auth`) so `pnpm --filter web exec better-auth migrate --yes` works. |

## Open Questions

None — Module 2 is complete, reviewed, and verified locally on `main`.
