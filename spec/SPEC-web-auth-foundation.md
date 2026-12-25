# Spec: Web App, Auth & Database Foundation — V1

- **Module ID:** `web-auth-foundation` (from [capability-map.md](./capability-map.md))
- **Status:** Shipped (2026-12-25)

## Objective

Stand up the **authenticated full-stack vertical skeleton** connecting the Next.js web app (`apps/web`), Better Auth (PostgreSQL + EdDSA JWT/JWKS), and the FastAPI backend (`apps/api`) over a single local Docker PostgreSQL database — **without touching `apps/agent`, LiveKit, object storage, Redis, or any future domain tables**.

When Module 2 is done, a real user can open `http://localhost:3000` in a browser, create an account with email + password, sign in, land on a server-guarded `/dashboard` page that verifies their identity end-to-end against FastAPI (`GET /api/me` using a Better Auth Bearer JWT verified via JWKS), and sign out cleanly. Every subsequent module (Modules 3–6) builds directly on this verified Auth + Web + API + Postgres loop.

### Strict Just-in-Time Rule

Only infrastructure, tables, and endpoints actively used by Module 2 are built here:
- **Included:** Docker `postgres:16-alpine` (bound to `127.0.0.1:5432`), Better Auth's 5 auth tables (`user`, `session`, `account`, `verification`, `jwks`), FastAPI + async SQLAlchemy + Alembic (with both `include_name` and `include_object` Better Auth table guards), Better Auth JWKS Bearer JWT verification, Sign Up / Sign In / server-guarded Dashboard UI calling `GET /api/me`.
- **Not included yet:** No `resumes`, `interviews`, `transcript_turns`, `interview_events`, `interview_reports`, or `user_memories` tables; no `fake-gcs-server`; no `redis`/ARQ; no `packages/caliber-shared`; no `apps/agent` changes.

## Tech Stack

- **Local Infrastructure (`docker-compose.yml`):**
  - `postgres:16-alpine` (named volume, healthcheck via `pg_isready`, bound to `127.0.0.1:5432:5432`)
- **Frontend (`apps/web`, managed by `pnpm` workspace at repo root):**
  - **Node `>=24`**, **`pnpm`** (root `pnpm-workspace.yaml` with `packages: ["apps/*"]` and root `allowBuilds` for pnpm 12 `strictDepBuilds`; root `package.json` defines `packageManager`; no nested `apps/web/pnpm-workspace.yaml`)
  - **Next.js (App Router, TypeScript, React 19+)** + **Tailwind CSS v4**
  - **HeroUI v3** (`@heroui/react`, `@heroui/styles` — Tailwind v4 native, no `<HeroUIProvider>` wrapper needed; `@import "tailwindcss";` strictly before `@import "@heroui/styles";`; use `next/link` for client-side navigation)
  - **Client API & Forms:** `axios` (shared client + Bearer JWT interceptor), `@tanstack/react-query` (server-state fetching without `useEffect`), `react-hook-form` + `zod` + `@hookform/resolvers` (typed schema validation inside HeroUI `Form` with `method="post"`), `@types/node@^24` + `engines.node >=24`
  - **Better Auth:** `better-auth`, `pg`, `@types/pg`, plus devDependency **`auth`** (`pnpm --filter web add -D auth`, which provides the `better-auth` CLI binary for `better-auth migrate`)
    - Configured with `emailAndPassword`, `jwt()` (default `EdDSA` / `Ed25519` JWKS at `/api/auth/jwks`), and `nextCookies()` (**last** in `plugins`)
- **Backend (`apps/api`, added to root `uv` workspace `members = ["apps/agent", "apps/api"]` together with its `pyproject.toml`):**
  - **Python `>=3.12`**, installed via `uv add` (never hand-pinned):
    - Core (Task 2a/2b): `fastapi[standard]`, `sqlalchemy[asyncio]`, `psycopg[binary]`, `alembic`, `pydantic-settings` (reads repo-root `.env` natively — no `python-dotenv` needed)
    - Auth (Task 3): `pyjwt[crypto]` (for `EdDSA` / `Ed25519` JWKS verification via `PyJWKClient`)
  - **Dev & Test (`uv add --dev`):** `pytest`, `pytest-asyncio`, `httpx`, `ruff`

## Commands

```bash
# 1. Start local PostgreSQL and wait until healthy
docker compose up -d --wait postgres

# 2. Install JS & Python dependencies
pnpm install
uv sync --all-packages

# 3. Apply Better Auth schema migrations (creates user, session, account, verification, jwks)
pnpm --filter web exec better-auth migrate --yes

# 4. Run Alembic migrations (initial empty baseline; verifies Better Auth tables are ignored)
uv run --package caliber-api alembic -c apps/api/alembic.ini upgrade head
uv run --package caliber-api alembic -c apps/api/alembic.ini check

# 5. Start FastAPI dev server (http://localhost:8000) and Next.js dev server (http://localhost:3000)
uv run --directory apps/api fastapi dev
pnpm --filter web dev

# 6. Lint, typecheck, build & test
uv run --package caliber-api ruff check apps/api/
uv run --package caliber-api ruff format --check apps/api/
uv run --package caliber-api pytest apps/api/tests -v
pnpm --filter web lint
pnpm --filter web typecheck
pnpm --filter web build
```

*(Note: `apps/web/package.json` defines `"typecheck": "next typegen && tsc --noEmit"` so typechecking works cleanly on a fresh checkout.)*

## Project Structure

```
caliber-ai/
├── docker-compose.yml                  # postgres:16-alpine bound to 127.0.0.1:5432 (fake-gcs-server in M3, redis in M5)
├── pnpm-workspace.yaml                 # packages: ["apps/*"] + root allowBuilds for pnpm 12 strictDepBuilds
├── pnpm-lock.yaml                      # Root pnpm lockfile
├── package.json                        # Root workspace packageManager + convenience scripts
├── pyproject.toml                      # uv workspace members = ["apps/agent", "apps/api"], testpaths, ruff config
├── uv.lock                             # Root Python lockfile
├── .env.example                        # Adds DATABASE_URL, BETTER_AUTH_SECRET, BETTER_AUTH_URL, BETTER_AUTH_JWKS_URL, NEXT_PUBLIC_API_URL, API_CORS_ORIGINS
├── .gitignore                          # Excludes .env, .env.*, next-env.d.ts, *.tsbuildinfo, .next/, etc.
├── docs/
│   └── code-map.md                     # Updated with every new file in apps/api and apps/web
├── apps/
│   ├── api/
│   │   ├── pyproject.toml              # [tool.fastapi] entrypoint = "caliber_api.main:app"
│   │   ├── alembic.ini                 # script_location = %(here)s/alembic (URL passed in code, not .ini)
│   │   ├── alembic/
│   │   │   ├── env.py                  # Sync Alembic env (postgresql+psycopg://) importing filters from caliber_api.db
│   │   │   └── versions/               # Initial empty baseline revision (app tables added in M3+)
│   │   ├── src/caliber_api/
│   │   │   ├── __init__.py
│   │   │   ├── config.py               # Pydantic Settings (env_ignore_empty=True, str URLs w/ .rstrip("/"), NoDecode CORS list)
│   │   │   ├── db.py                   # AsyncEngine (connect_timeout), Base, get_db_session, BETTER_AUTH_TABLES + alembic_include_name/object
│   │   │   ├── auth.py                 # AuthenticatedUser + sync def get_current_user using PyJWKClient (EdDSA, timeout=5)
│   │   │   ├── errors.py               # Starlette HTTPException + RequestValidationError handlers + 500 envelope middleware inside CORS
│   │   │   ├── routes/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── health.py           # GET /health (verifies live DB connectivity via SELECT 1)
│   │   │   │   └── me.py               # GET /api/me (protected by CurrentUserDep; returns verified user claims)
│   │   │   └── main.py                 # Module-level app = FastAPI(...), 500 middleware wrapped by CORSMiddleware, lifespan, routers
│   │   └── tests/
│   │       ├── conftest.py             # FakeDbSession double + ASGI AsyncClient fixture
│   │       ├── test_health.py          # GET /health (200 ok + 503 DB down), 404/422/500 envelopes, CORS preflight & 500 CORS, lifespan lifecycle
│   │       ├── test_auth.py            # Ephemeral Ed25519 keypair + JWK stub; valid JWT, invalid/missing claims (401), JWKS down/empty/non-JSON (503)
│   │       └── test_alembic.py         # Tests both alembic_include_name and alembic_include_object from caliber_api.db
│   └── web/
│       ├── package.json                # Next.js, React 19, Tailwind v4, HeroUI v3, Better Auth, pg, axios, TanStack Query, React Hook Form, Zod, -D auth
│       ├── next.config.ts              # Imports load-root-env first, poweredByHeader: false, baseline security headers, @tailwindcss/turbopack
│       ├── eslint.config.mjs           # Next.js ESLint config
│       ├── tsconfig.json
│       └── src/
│           ├── components/
│           │   ├── brand-mark.tsx      # Shared Caliber AI mark & wordmark link
│           │   └── auth-shell.tsx      # Server Component HeroUI Card wrapper for /sign-in and /sign-up
│           ├── lib/
│           │   ├── load-root-env.ts    # Loads repo-root .env via Node 24 process.loadEnvFile() guarded by existsSync (non-overriding)
│           │   ├── auth.ts             # Imports load-root-env first (NO "server-only"); pg.Pool w/ error listener, emailAndPassword, jwt(), nextCookies()
│           │   ├── session.ts          # Shared server getSession() helper
│           │   ├── auth-client.ts      # createAuthClient({ plugins: [jwtClient()] })
│           │   └── api-client.ts       # Axios instance attaching Better Auth JWT Bearer token to FastAPI calls
│           └── app/
│               ├── globals.css         # @import "tailwindcss"; followed by @import "@heroui/styles";
│               ├── providers.tsx       # Client QueryClientProvider for TanStack Query
│               ├── layout.tsx          # Clean typography, metadata, theme foundation, <Providers>
│               ├── error.tsx           # Root App Router error boundary with retry action
│               ├── page.tsx            # Static Caliber AI landing page → Sign In / Create Account CTAs
│               ├── api/auth/[...all]/route.ts  # toNextJsHandler(auth)
│               ├── sign-in/
│               │   ├── page.tsx        # Server-guarded sign-in page (redirects to /dashboard if signed in)
│               │   └── sign-in-form.tsx  # React Hook Form + Zod + HeroUI v3 Form (method="post")
│               ├── sign-up/
│               │   ├── page.tsx        # Server-guarded sign-up page (redirects to /dashboard if signed in)
│               │   └── sign-up-form.tsx  # React Hook Form + Zod + HeroUI v3 Form (method="post")
│               └── dashboard/
│                   ├── page.tsx        # Server Component guard & workspace layout
│                   ├── sign-out-button.tsx  # Client Sign Out button clearing QueryClient cache
│                   └── backend-verification-card.tsx  # TanStack Query + Axios live GET /api/me status card
```

## API Contracts & Error Semantics

All `apps/api` errors (including Starlette `HTTPException` 404/405, auth 401/503, `RequestValidationError` 422, and unhandled 500s) return one consistent JSON envelope:

```json
{
  "error": {
    "code": "UNAUTHORIZED",
    "message": "Invalid or expired authentication token."
  }
}
```

- **CORS on 500s:** Unhandled exceptions are converted into `{ "error": { "code": "INTERNAL_SERVER_ERROR", "message": "An unexpected error occurred." } }` inside a middleware added **before** `CORSMiddleware` (so `CORSMiddleware` sits outermost and still attaches `Access-Control-Allow-Origin` on 500 responses).

### Endpoints (Module 2)

| Method & Path | Auth | Request | Success Response | Error Cases |
|---|---|---|---|---|
| `GET /health` | None | — | `200` `{"status": "ok", "database": "ok"}` | `503` `SERVICE_UNAVAILABLE` if Postgres `SELECT 1` fails or times out |
| `GET /api/me` | `Authorization: Bearer <BetterAuth JWT>` | — | `200` `{"user_id": "...", "email": "...", "name": "..."}` | `401` `UNAUTHORIZED` (missing, malformed, expired, bad sig, wrong alg, unknown `kid`, missing `sub`, wrong `iss`/`aud`); `503` `SERVICE_UNAVAILABLE` if JWKS endpoint is unreachable |

### Better Auth ↔ FastAPI JWT Contract & Operational Notes

- **Issuer (`iss`) & Audience (`aud`):** Better Auth signs both as `new URL(BETTER_AUTH_URL).origin` (no trailing slash). FastAPI stores `BETTER_AUTH_URL` as `str` with `.rstrip("/")` (never `AnyHttpUrl`, which appends `/`).
- **JWKS URL:** `BETTER_AUTH_JWKS_URL` (optional; `env_ignore_empty=True` so a blank value falls back to `{BETTER_AUTH_URL}/api/auth/jwks`; configurable separately for Docker/Cloud Run internal URLs).
- **Algorithm & Claims:** `EdDSA` (`Ed25519`). Verification enforces `options={"require": ["exp", "iss", "aud", "sub"]}` and extracts `user_id` from `sub` (note for Module 3: Better Auth user IDs are `text`, not `uuid`).
- **Thread-safe non-blocking verification:** `get_current_user` is a plain `def` (so FastAPI runs synchronous `PyJWKClient` HTTP fetches in its threadpool without blocking the asyncio loop), configured with `timeout=5` and default JWK Set cache (`lifespan=300`, without unbounded `cache_keys=True`).
- **Exception mapping:** Catch `(PyJWKClientConnectionError, PyJWKSetError, json.JSONDecodeError)` → `503 SERVICE_UNAVAILABLE`, then `PyJWTError` (covering unknown `kid` `PyJWKClientError` and all `InvalidTokenError`s) → `401 UNAUTHORIZED`.
- **Expected stateless JWT behaviors:**
  1. Issued JWTs remain valid until expiry (default **15 minutes**) even after sign-out (standard stateless JWT tradeoff; acceptable for V1).
  2. Rotating `BETTER_AUTH_SECRET` makes existing encrypted keys in Better Auth's `jwks` table undecryptable — clear the `jwks` table when changing `BETTER_AUTH_SECRET` in local dev.
- **Database guard for Module 3+:** Both `alembic_include_name` and `alembic_include_object` live in `caliber_api/db.py` and exclude Better Auth's 5 tables (`user`, `session`, `account`, `verification`, `jwks`) so future FK stubs (e.g. `resumes.user_id → user.id` in Module 3) never trigger `CREATE TABLE user` or `DROP TABLE user` during autogenerate. Always run Better Auth migrations before Alembic migrations on a fresh database.

## Code Style

- Follow official FastAPI guidance (`Annotated` dependency aliases, module-level `app = FastAPI()`, typed return models, plain `def` for sync/blocking dependencies like `PyJWKClient`, `async def` for async DB I/O).
- Keep `apps/web` clean, accessible, production-quality HeroUI v3 (compound components, Tailwind v4 tokens, `next/link` for navigation, no cookie-only auth middleware bypasses).

```python
from fastapi import APIRouter

from caliber_api.auth import AuthenticatedUser, CurrentUserDep

router = APIRouter(prefix="/api", tags=["auth"])


@router.get("/me")
async def read_current_user(user: CurrentUserDep) -> AuthenticatedUser:
    return user
```

## Testing & Runtime Verification Strategy

1. **API Unit & Integration Tests (`apps/api/tests/`):**
   - `test_auth.py`: Generates a real ephemeral Ed25519 keypair + JWK and stubs `PyJWKClient.fetch_data` (exercising real `kid` matching + `EdDSA` verification). Covers valid token (`200`), missing/malformed header, expired, bad signature, wrong algorithm, wrong issuer, wrong audience, missing `sub`, unknown `kid` (`401`), and unreachable JWKS (`503`).
   - `test_health.py`: Tests `GET /health` happy path (`200`), DB-down (`503`), Starlette `404` error envelope, and unhandled `500` error envelope preserving CORS `Access-Control-Allow-Origin` header.
   - `test_alembic.py`: Imports `BETTER_AUTH_TABLES`, `alembic_include_name`, and `alembic_include_object` directly from `caliber_api.db` and verifies all 5 Better Auth tables are excluded while app tables are included.
2. **Early Real Token Contract Check (End of Task 4):**
   - Against live Postgres + FastAPI (`:8000`) + Next.js (`:3000`), run a curl round-trip: sign up via `/api/auth/sign-up/email` with a cookie jar → fetch JWT from `/api/auth/token` → call `GET http://localhost:8000/api/me` with `Authorization: Bearer <jwt>` → assert `200 OK` with matching `user_id` & `email`.
3. **Web Static Verification:**
   - `pnpm --filter web typecheck` (`next typegen && tsc --noEmit`), `pnpm --filter web lint`, and `pnpm --filter web build` all pass cleanly.
4. **Real End-to-End Runtime Verification (Live Browser, Task 6):**
   - Unauthenticated `/dashboard` redirects to `/sign-in` via server-side `auth.api.getSession({ headers: await headers() })`.
   - Sign up on `/sign-up` → redirected to `/dashboard` → fetches Better Auth JWT via `authClient.token()` → calls `GET http://localhost:8000/api/me` → renders verified account & backend status (`200 OK`, zero CORS errors, zero console errors).
   - Sign out → session cleared → `/dashboard` redirects to `/sign-in` → Sign in works cleanly.
   - Existing `apps/agent` offline tests (`pytest apps/agent/tests -m "not live"`) still pass untouched.

## Boundaries

- **Always:**
  - Install packages via `uv add` and `pnpm add` (never hand-pin versions).
  - Keep Better Auth tables strictly owned by Better Auth and excluded from Alembic via both `include_name` and `include_object`.
  - Validate JWT signature (`EdDSA`), `exp`, `iss`, `aud`, and `sub` on every protected FastAPI endpoint.
  - Keep all error responses (including 404/405/500) in `{ "error": { "code", "message", "details?" } }` with CORS headers preserved.
  - Append to existing `.env` when adding new local keys; never overwrite existing `SARVAM_API_KEY` or `LIVEKIT_*` values.
  - Update `docs/code-map.md` after every slice.
- **Ask first:**
  - Adding OAuth social providers (Google/GitHub) or email-verification SMTP providers (V1 auth is email + password only).
  - Adding any new domain database tables before the module that uses them.
- **Never:**
  - Create `resumes`, `interviews`, `transcript_turns`, `interview_events`, `interview_reports`, or `user_memories` tables in Module 2.
  - Add `fake-gcs-server`, `redis`/ARQ, `packages/caliber-shared`, or `apps/agent` changes in Module 2.
  - Let Alembic touch Better Auth tables.
  - Add `import "server-only"` to `apps/web/src/lib/auth.ts` (breaks Better Auth CLI).
  - Commit `.env`, `.env.local`, or real secrets.

## Success Criteria

1. `docker compose up -d --wait postgres`, `pnpm --filter web exec better-auth migrate --yes`, `uv run --package caliber-api alembic -c apps/api/alembic.ini upgrade head`, and `alembic -c apps/api/alembic.ini check` all succeed cleanly on a fresh database with zero drift against Better Auth's 5 tables.
2. `uv run --package caliber-api pytest apps/api/tests -v`, `ruff check`, `ruff format --check`, and `apps/agent` offline tests all pass.
3. `pnpm --filter web typecheck`, `lint`, and `build` all pass with HeroUI v3 + Tailwind v4 properly loaded.
4. In a live browser session on `http://localhost:3000`, a user can sign up, sign in, view `/dashboard` displaying their live FastAPI-verified identity from `GET http://localhost:8000/api/me` (via Better Auth EdDSA JWT + JWKS), and sign out — with zero console or CORS errors.
5. `docs/code-map.md` and `README.md` are updated with every new file and local run command.

## Out of Scope (Deferred)

- **GCS / `fake-gcs-server`, `packages/caliber-shared`, `resumes` & `interviews` tables, Resume PDF upload/parse, `sarvam-105b` plan generation, and DPDP consent/deletion design for resumes & voice PII** → Module 3 (`resume-jd-intake`)
- **LiveKit room creation/dispatch, browser voice room UI, `apps/agent` API integration** → Module 4 (`live-interview-room`)
- **Agent audio upload, `transcript_turns`/`interview_events`/`interview_reports`, Redis + ARQ evaluator, Report Page & synced audio player** → Module 5 (`recording-and-report`)
- **`user_memories`, cross-session mistake tracking & retake flow** → Module 6 (`memory-retakes`)
- **OAuth social login (Google/GitHub) & email verification emails** → post-V1
- **Production Dockerfiles, full CSP/HSTS headers, & GCP deployment** → Module 7 (`gcp-deploy`)

## Resolved Decisions

1. **Email + password auth only for V1:** Confirmed for the entire hackathon — no Google/GitHub OAuth setup.
2. **Database driver:** Confirmed `psycopg[binary]` (`postgresql+psycopg://`) in `apps/api` (works for both async FastAPI and sync Alembic) while normalizing the shared `DATABASE_URL` (`postgresql://...`) used by Better Auth's `pg.Pool` in `apps/web`.
3. **Zero domain tables in Module 2:** Confirmed — only Better Auth's 5 tables + `alembic_version` exist in Postgres after Module 2; `resumes` & `interviews` arrive in Module 3.
