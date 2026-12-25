# Tasks: Web App, Auth & Database Foundation (Module 2)

> Linked plan: [tasks/plan.md](./plan.md) | Source spec: [spec/SPEC-web-auth-foundation.md](../spec/SPEC-web-auth-foundation.md)

## Task 1: Add Docker PostgreSQL & root workspace configuration

**Description:** Add `docker-compose.yml` running `postgres:16-alpine` bound to `127.0.0.1:5432` with a healthcheck and persistent volume, create root `pnpm-workspace.yaml` (including `allowBuilds` for pnpm 12 `strictDepBuilds`) and root `package.json` (`packageManager` + convenience scripts), add `next-env.d.ts` and `*.tsbuildinfo` to `.gitignore`, and document the new local env vars in `.env.example` (appending local defaults to `.env` without overwriting existing keys).

**Acceptance criteria:**
- [x] `docker-compose.yml` defines only `postgres:16-alpine` (no `fake-gcs-server` or `redis` yet), bound to `127.0.0.1:5432:5432`, with `pg_isready` healthcheck.
- [x] `pnpm-workspace.yaml` configures `packages: ["apps/*"]` and root `allowBuilds` (`sharp: false`, `unrs-resolver: false`); root `package.json` specifies `packageManager`.
- [x] `.gitignore` excludes `next-env.d.ts` and `*.tsbuildinfo` in addition to `.env`, `.env.*`, `.next/`, etc.
- [x] `.env.example` documents `DATABASE_URL`, `BETTER_AUTH_SECRET`, `BETTER_AUTH_URL`, `BETTER_AUTH_JWKS_URL`, `NEXT_PUBLIC_API_URL`, and `API_CORS_ORIGINS`; existing `.env` keys (`SARVAM_API_KEY`, `LIVEKIT_*`) are preserved untouched.
- [x] `docker compose up -d --wait postgres` succeeds cleanly.

**Verification:**
- [x] `docker compose up -d --wait postgres && docker compose ps` shows `postgres` healthy on `127.0.0.1:5432`
- [x] `git status` confirms `.env` stays gitignored

**Dependencies:** None

**Files likely touched:**
- `docker-compose.yml`
- `pnpm-workspace.yaml`
- `package.json`
- `.env.example`
- `.gitignore`

**Estimated scope:** Small (5 files)

---

## Task 2a: Bootstrap `apps/api` package, DB connection, CORS-safe errors & `GET /health`

**Description:** Create `apps/api/pyproject.toml`, register `apps/api` in root `pyproject.toml` (`[tool.uv.workspace]`, `known-first-party`, and `testpaths`), install core dependencies via `uv add` (`fastapi[standard]`, `sqlalchemy[asyncio]`, `psycopg[binary]`, `pydantic-settings`, plus dev deps `pytest`, `pytest-asyncio`, `httpx`, `ruff`), and implement `config.py` (shared `DATABASE_URL` normalization, `env_ignore_empty=True`, `str.rstrip("/")` URLs, `NoDecode` comma-split CORS origins), `db.py` (async engine with `connect_timeout`, `Base`, `get_db_session`), `errors.py` (Starlette `HTTPException`, `RequestValidationError`, and inner 500 JSON middleware wrapped by `CORSMiddleware`), `routes/health.py`, `main.py`, and `test_health.py`.

**Acceptance criteria:**
- [x] `apps/api/pyproject.toml` sets `[tool.fastapi] entrypoint = "caliber_api.main:app"` and resolves all deps via `uv add` (no `python-dotenv`, no `pyjwt` yet).
- [x] `config.py` normalizes `postgresql://` → `postgresql+psycopg://`, strips trailing slashes on auth URLs, splits comma-separated `API_CORS_ORIGINS`, and ignores empty env vars so blank `BETTER_AUTH_JWKS_URL=` falls back cleanly.
- [x] `errors.py` formats Starlette 404/405, FastAPI 422, and unhandled 500s into `{ "error": { "code", "message", "details?" } }`, with CORS headers still present on 500 responses.
- [x] `GET /health` runs `SELECT 1` with a bounded `connect_timeout` (`200` ok, `503` degraded).
- [x] `test_health.py` passes (covering 200 ok, 503 DB failure, 404 error envelope, and 500 error envelope with `Origin` CORS header).

**Verification:**
- [x] `uv run --package caliber-api pytest apps/api/tests/test_health.py -v`
- [x] `uv run --package caliber-api ruff check apps/api/ && uv run --package caliber-api ruff format --check apps/api/`

**Dependencies:** Task 1

**Files likely touched:**
- `pyproject.toml`
- `uv.lock`
- `apps/api/pyproject.toml`
- `apps/api/src/caliber_api/__init__.py`
- `apps/api/src/caliber_api/config.py`
- `apps/api/src/caliber_api/db.py`
- `apps/api/src/caliber_api/errors.py`
- `apps/api/src/caliber_api/routes/__init__.py`
- `apps/api/src/caliber_api/routes/health.py`
- `apps/api/src/caliber_api/main.py`
- `apps/api/tests/conftest.py`
- `apps/api/tests/test_health.py`

**Estimated scope:** Medium (backend package bootstrap — small single-purpose files)

---

## Task 2b: Wire Alembic (sync template + Better Auth guards) & initial baseline

**Description:** Add `alembic` via `uv add --package caliber-api alembic`, define `BETTER_AUTH_TABLES`, `alembic_include_name`, and `alembic_include_object` in `caliber_api/db.py`, configure `apps/api/alembic.ini` (`script_location = %(here)s/alembic`) and sync `apps/api/alembic/env.py` (passing `settings.sqlalchemy_database_url` directly to `create_engine`, never through `.ini`), create an empty initial baseline migration, apply it to Docker Postgres, and add `test_alembic.py`.

**Acceptance criteria:**
- [x] `caliber_api/db.py` exports `BETTER_AUTH_TABLES`, `alembic_include_name`, and `alembic_include_object` excluding `user`, `session`, `account`, `verification`, and `jwks` while permitting app tables.
- [x] `apps/api/alembic/env.py` imports both filters from `caliber_api.db`, registers both `include_name` and `include_object`, and reads the URL directly from `get_settings().sqlalchemy_database_url`.
- [x] `alembic -c apps/api/alembic.ini upgrade head` and `alembic -c apps/api/alembic.ini check` succeed against local Docker Postgres with zero domain tables created.
- [x] `test_alembic.py` imports and tests both `alembic_include_name` and `alembic_include_object` cleanly without invoking Alembic runtime globals.

**Verification:**
- [x] `uv run --package caliber-api alembic -c apps/api/alembic.ini upgrade head && uv run --package caliber-api alembic -c apps/api/alembic.ini check`
- [x] `uv run --package caliber-api pytest apps/api/tests/test_alembic.py -v`
- [x] `uv run --package caliber-api ruff check apps/api/`

**Dependencies:** Task 2a

**Files likely touched:**
- `apps/api/pyproject.toml`
- `uv.lock`
- `apps/api/src/caliber_api/db.py`
- `apps/api/alembic.ini`
- `apps/api/alembic/env.py`
- `apps/api/alembic/versions/*_initial_baseline.py`
- `apps/api/tests/test_alembic.py`

**Estimated scope:** Small–Medium (5–6 files)

---

## Task 3: Add Better Auth `EdDSA` JWKS verifier & protected `GET /api/me`

**Description:** Install `pyjwt[crypto]` via `uv add --package caliber-api "pyjwt[crypto]"`, implement `apps/api/src/caliber_api/auth.py` with a sync `def get_current_user` dependency (so FastAPI executes blocking `PyJWKClient` fetches in its threadpool, with `timeout=5`, `lifespan=300`, no `cache_keys=True`, `algorithms=["EdDSA"]`, `options={"require": ["exp", "iss", "aud", "sub"]}`, mapping `(PyJWKClientConnectionError, PyJWKSetError, json.JSONDecodeError)` → `503` and `PyJWTError` → `401`), expose `GET /api/me` in `routes/me.py`, and add thorough Ed25519 tests in `test_auth.py`.

**Acceptance criteria:**
- [x] `get_current_user` is a plain `def` using `PyJWKClient(timeout=5, lifespan=300)` without `cache_keys=True`.
- [x] `GET /api/me` returns `200` `{"user_id", "email", "name"}` (with `user_id` from `sub`) for valid `EdDSA` tokens.
- [x] Returns `401 UNAUTHORIZED` for missing/malformed header, expired token, wrong signature, wrong algorithm, wrong `iss`, wrong `aud`, missing `sub`, and unknown `kid`; returns `503 SERVICE_UNAVAILABLE` when JWKS fetch cannot connect.
- [x] `test_auth.py` generates an ephemeral Ed25519 keypair and stubs `PyJWKClient.fetch_data` so real `kid` lookup and signature verification are exercised.

**Verification:**
- [x] `uv run --package caliber-api pytest apps/api/tests -v`
- [x] `uv run --package caliber-api ruff check apps/api/ && uv run --package caliber-api ruff format --check apps/api/`
- [x] `uv run --package caliber-agent pytest apps/agent/tests -m "not live" -v`

**Dependencies:** Task 2a

**Files likely touched:**
- `apps/api/pyproject.toml`
- `uv.lock`
- `apps/api/src/caliber_api/auth.py`
- `apps/api/src/caliber_api/routes/me.py`
- `apps/api/src/caliber_api/main.py`
- `apps/api/tests/conftest.py`
- `apps/api/tests/test_auth.py`

**Estimated scope:** Small–Medium (5–6 files)

---

## Checkpoint: Backend Foundation Verified
- [x] Docker PostgreSQL healthy & Alembic baseline applied
- [x] All `apps/api` tests (`test_health`, `test_alembic`, `test_auth`), `ruff`, and `apps/agent` offline tests pass

---

## Task 4: Scaffold `apps/web` (Next.js + Tailwind v4 + HeroUI v3), wire Better Auth & prove live JWT contract

**Description:** Scaffold Next.js App Router (TypeScript + Tailwind v4) in `apps/web` with `--skip-install` (deleting any nested `apps/web/pnpm-workspace.yaml`), install `@heroui/react`, `@heroui/styles`, `better-auth`, `pg`, `@types/pg`, and devDependency `auth` via `pnpm add`, add `"typecheck": "next typegen && tsc --noEmit"`, configure `globals.css` (`@import "tailwindcss";` strictly before `@import "@heroui/styles";`), create `src/lib/load-root-env.ts` (`process.loadEnvFile()` guarded by `existsSync`, imported first by both `next.config.ts` and `src/lib/auth.ts`), wire Better Auth (`pg.Pool`, `emailAndPassword`, `jwt()`, `nextCookies()` last, no `"server-only"`), run Better Auth DB migrate + `alembic check`, and prove the real `Better Auth → /api/auth/token → FastAPI /api/me` contract live via curl.

**Acceptance criteria:**
- [x] Single root `pnpm-workspace.yaml` + `pnpm-lock.yaml` install cleanly under pnpm 12 (`strictDepBuilds` satisfied).
- [x] `apps/web/src/lib/load-root-env.ts` loads repo-root `.env` without overriding existing env vars and is imported first in `next.config.ts` and `src/lib/auth.ts`.
- [x] `pnpm --filter web exec better-auth migrate --yes` creates `user`, `session`, `account`, `verification`, and `jwks` cleanly in Docker Postgres.
- [x] `uv run --package caliber-api alembic -c apps/api/alembic.ini check` reports zero drift against Better Auth's 5 tables.
- [x] Live curl smoke test (sign up with cookie jar → `GET /api/auth/token` → `GET http://localhost:8000/api/me` with `Authorization: Bearer <jwt>`) returns `200 OK` with the signed-up user's `user_id` and `email`.

**Verification:**
- [x] `pnpm --filter web exec better-auth migrate --yes`
- [x] `uv run --package caliber-api alembic -c apps/api/alembic.ini check`
- [x] Live curl check against `:3000` + `:8000` returning `200 OK` from `/api/me`
- [x] `pnpm --filter web typecheck && pnpm --filter web lint`

**Dependencies:** Task 1, Task 2b, Task 3

**Files likely touched:**
- `pnpm-lock.yaml`
- `apps/web/package.json`
- `apps/web/next.config.ts`
- `apps/web/eslint.config.mjs`
- `apps/web/tsconfig.json`
- `apps/web/src/app/globals.css`
- `apps/web/src/app/layout.tsx`
- `apps/web/src/lib/load-root-env.ts`
- `apps/web/src/lib/auth.ts`
- `apps/web/src/lib/auth-client.ts`
- `apps/web/src/app/api/auth/[...all]/route.ts`

**Estimated scope:** Medium (Next.js scaffold + Better Auth setup)

---

## Task 5: Build Auth pages (`/`, `/sign-in`, `/sign-up`) & server-guarded `/dashboard` wired to FastAPI `/api/me`

**Description:** Build a clean, cohesive Caliber AI UI using HeroUI v3 components (verified against HeroUI v3 MCP component docs) and `next/link` for client navigation: a crisp landing page (`/`), email + password `/sign-in` and `/sign-up` pages with validation and clear error feedback, a typed `src/lib/api-client.ts` that fetches a Better Auth JWT via `authClient.token()` and attaches `Authorization: Bearer`, and a Server Component-guarded `/dashboard` (`auth.api.getSession({ headers: await headers() })` → `redirect("/sign-in")`) that verifies live identity against FastAPI `GET /api/me` and supports Sign Out.

**Acceptance criteria:**
- [x] `dashboard/page.tsx` enforces authentication on the server via `auth.api.getSession({ headers: await headers() })` and redirects unauthenticated visitors to `/sign-in`; `/sign-in` and `/sign-up` redirect authenticated visitors to `/dashboard`.
- [x] `/sign-up` creates a real account in Postgres and redirects to `/dashboard`; `/sign-in` authenticates an existing account and redirects to `/dashboard`.
- [x] `src/lib/api-client.ts` obtains a Better Auth JWT via `authClient.token()` and sends `Authorization: Bearer` to `${NEXT_PUBLIC_API_URL}/api/me`.
- [x] `/dashboard` renders account details, live FastAPI `/api/me` verification status, and a working Sign Out button.
- [x] `pnpm --filter web typecheck`, `lint`, and `build` all pass cleanly.

**Verification:**
- [x] `pnpm --filter web typecheck && pnpm --filter web lint && pnpm --filter web build`

**Dependencies:** Task 4

**Files likely touched:**
- `apps/web/src/lib/api-client.ts`
- `apps/web/src/app/page.tsx`
- `apps/web/src/app/sign-in/page.tsx`
- `apps/web/src/app/sign-up/page.tsx`
- `apps/web/src/app/dashboard/page.tsx`
- `apps/web/src/app/dashboard/sign-out-button.tsx`
- `apps/web/src/app/dashboard/backend-verification-card.tsx`

**Estimated scope:** Medium (6 files)

---

## Checkpoint: Full-Stack Static & Build Checks
- [x] `pnpm --filter web typecheck`, `lint`, and `build` pass
- [x] `apps/api` tests & lint pass; `apps/agent` offline tests pass

---

## Task 6: Live full-stack browser verification & update docs

**Description:** Start Docker Postgres, FastAPI (`uv run --directory apps/api fastapi dev`), and Next.js (`pnpm --filter web dev`) together and verify the complete user flow live in a real browser (unauthenticated redirect, Sign Up, `/dashboard` live `GET http://localhost:8000/api/me` `200 OK` with zero CORS/console errors, Sign Out, redirect, Sign In). Update `docs/code-map.md` and `README.md` with all new files and local run commands.

**Acceptance criteria:**
- [x] Live `GET http://localhost:8000/health` returns `200 {"status": "ok", "database": "ok"}`.
- [x] Live browser flow completes Sign Up → `/dashboard` (displaying live FastAPI-verified user ID & email from `/api/me`) → Sign Out → `/dashboard` redirect to `/sign-in` → Sign In, with zero console errors or CORS failures.
- [x] `docs/code-map.md` documents every new file in `apps/api`, `apps/web`, and root config; `README.md` documents how to start Postgres, API, and Web locally.

**Verification:**
- [x] Live browser & HTTP verification against running `:3000` and `:8000` servers
- [x] Final regression sweep: `apps/api` pytest + ruff, `apps/agent` offline pytest + ruff, `apps/web` typecheck + lint + build

**Dependencies:** Task 5

**Files likely touched:**
- `docs/code-map.md`
- `README.md`

**Estimated scope:** Small (2 files + live verification)

---

## Checkpoint: Module 2 (`web-auth-foundation`) Complete
- [x] All tests, lint, format, typecheck, and build checks pass across `apps/agent`, `apps/api`, and `apps/web`
- [x] Live full-stack Auth → JWT/JWKS → FastAPI → Postgres flow verified in browser
- [x] Clean atomic commits on `main`
- [x] Ready for Module 3 (`resume-jd-intake`)
