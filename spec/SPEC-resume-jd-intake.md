# Spec: Resume, Job Description & Interview Plan Intake — V1

- **Module ID:** `resume-jd-intake` (from [capability-map.md](./capability-map.md))
- **Status:** Reviewed (Opus 5.6 `xhigh` findings addressed; awaiting user approval to start Task 1a)
- **Depends on:** Module 1 (`voice-agent`), Module 2 (`web-auth-foundation`)

## Objective

Turn Caliber AI's authenticated shell into an **asynchronous, personalized interview preparation pipeline**. A signed-in user can:
1. Upload a **Resume PDF** (stored permanently in object storage and extracted section-by-section into validated Pydantic JSON via **Sarvam Document AI `extract`**).
2. Provide a **Job Description (JD)** via any of three input modes — **paste a job URL** (scraped via **Firecrawl**, with LinkedIn URLs rejected immediately in UI and API), **upload a JD PDF** (stored permanently in object storage and extracted via **Sarvam Document AI `extract`**), or **paste raw JD text** — and extract it into validated Pydantic JSON.
3. Or click a **Demo Quick-Fill Preset** (*Full-Stack + AI Engineer* or *Backend Software Engineer*) to immediately populate realistic structured Resume + JD records without uploading files (idempotent per user + preset).
4. Trigger **`sarvam-105b`** to generate a tailored, schema-validated **`InterviewBrief`** and view the **Interview Plan Preview** page, ready to launch into the live voice room in Module 4.

All external AI/scraping work (Sarvam Document AI, Firecrawl, `sarvam-105b`) executes asynchronously in a **Redis + ARQ background worker** so HTTP requests return immediately (`202 Accepted` in <200ms) while the web UI tracks live stage progress via **TanStack Query conditional HTTP polling**.

### Strict Just-in-Time Rule

- **Included in Module 3:** `fsouza/fake-gcs-server`, `redis:7-alpine`, `arq` background worker (reused in Modules 5–6), `packages/caliber-shared` (shared Pydantic schemas + GCS-compatible `ObjectStorage`), `resumes` / `job_descriptions` / `interviews` tables + Alembic migration, generic async PDF & text extraction services, Firecrawl URL scraper, `sarvam-105b` interview planner, demo presets, intake & plan preview UI.
- **Explicitly deferred:** LiveKit room creation/tokens & browser voice UI (Module 4); audio recording upload, `transcript_turns`, `interview_events`, `interview_reports`, and post-call evaluation jobs (Module 5); `user_memories` retake injection (Module 6); manual resume/JD JSON editing UI (not needed for hackathon); GCS v4 Signed URLs (small PDFs upload directly via authenticated `multipart/form-data` for full `fake-gcs-server` parity).

## Tech Stack Additions

- **Local Infrastructure (`docker-compose.yml`):**
  - `fsouza/fake-gcs-server` bound to `127.0.0.1:4443`, started with `-scheme http -port 4443`, persistent named volume mounted at `/storage`, and `wget -qO- http://127.0.0.1:4443/_internal/healthcheck` healthcheck.
  - `redis:7-alpine` bound to `127.0.0.1:6379` with `redis-cli ping` healthcheck.
- **Shared Python Package (`packages/caliber-shared`, added to root `uv` workspace with `[tool.uv.sources] caliber-shared = { workspace = true }` in both `apps/agent` and `apps/api`):**
  - `pydantic` (single source of truth for `ExtractedResume`, `ExtractedJobDescription`, `InterviewPlanDraft`, `InterviewBrief`, and `pydantic_to_doc_ai_schema()`).
  - `google-cloud-storage` (`caliber_shared.storage.ObjectStorage` — kept out of `caliber_shared/__init__.py` so `apps/agent` doesn't import GCS yet; takes `api_endpoint` explicitly via `client_options={"api_endpoint": ...}` + `AnonymousCredentials()`, uses `bucket.blob()` rather than `get_blob()`, and exposes async methods backed by `asyncio.to_thread`).
- **Backend API & Worker (`apps/api`):**
  - `caliber-shared` (workspace dependency)
  - `sarvamai` (`>=0.1.52` — `AsyncSarvamAI` for Document AI `extract` and Chat Completions V2 `sarvam-105b`)
  - `firecrawl` (`>=4.0` — `AsyncFirecrawl` for scraping JD URLs to Markdown)
  - `arq` (`>=0.28` — pure async Redis job queue & worker with `keep_result=0`)
- **Frontend (`apps/web`):**
  - Reuses existing Next.js App Router, HeroUI v3, Tailwind v4, Axios (with per-request `120s` upload timeout), TanStack Query (`usePollingResource` conditional polling + explicit cache invalidation), React Hook Form, and Zod.

## Generic & Reusable Design (Resume ↔ Job Description Symmetry)

1. **Single Pydantic Schema Source (`packages/caliber-shared`):**
   - `ExtractedResume`, `ExtractedJobDescription`, `InterviewPlanDraft`, and `InterviewBrief` are Pydantic v2 `BaseModel`s with `ConfigDict(hide_input_in_errors=True)`.
   - All extracted `list[...]` fields attach a shared `BeforeValidator` (`none_to_empty_list`) and extracted scalars are optional (`str | None = None`) because Sarvam Document AI returns `null` for missing fields. Minimum usable content is validated explicitly after schema validation (rejecting e.g. an invoice uploaded as a resume or an empty JD).
   - `pydantic_to_doc_ai_schema(model_cls)` flattens `$ref`/`$defs`, preserves sibling `description` fields alongside `$ref`, unwraps `anyOf` nullables, and emits only Sarvam Document AI `extract`'s supported schema keywords (`type`, `properties`, `items`, `description`, `enum`) — stripping JSON Schema metadata `"title"` without touching any object property named `"title"`. Avoids `Literal`/`enum` inside array items.
2. **Unified PDF Intake (`services/pdf_intake.py`):**
   - One validator (`validate_pdf_upload`: `.pdf` extension, MIME check, `%PDF-` magic bytes, max `10 MiB`, sanitized filename capped at `255` chars) and one bucket key builder (`{prefix}/{user_id}/{doc_id}.pdf`) used identically by `resumes` and `job-descriptions`.
   - Early request-body protection (`max_body_size = 11 MiB`) returns our uniform `413 PAYLOAD_TOO_LARGE` JSON error envelope with CORS headers intact before buffering huge bodies.
3. **Generic Non-Blocking Extractors (`services/sarvam_extract.py`):**
   - `extract_pdf_to_model(pdf_bytes, filename, model_cls, instructions, idempotency_key)` — uses `AsyncSarvamAI` to submit/poll Document AI `extract` (`language="en-IN"`, `mode="basic"`, `idempotency_key=...`) and validates into `model_cls`. Accepts `partially_completed` only if extracted data passes minimum-usable-content checks. Used identically for Resume PDFs and JD PDFs.
   - `extract_text_to_model(text, model_cls, system_prompt, ...)` — uses `AsyncSarvamAI` `/v2/chat/completions` (`model="sarvam-105b"`, explicit `max_tokens=4096`, `reasoning_effort="low"`, `response_format={"type": "json_object"}`, JSON schema embedded in prompt, untrusted input delimited with XML tags against prompt injection), treats `finish_reason == "length"` as an error, validates via `model_cls.model_validate_json(...)`, and performs 1 automatic repair retry on schema error. Used for JD URL/text structuring and `InterviewPlanDraft` generation.
4. **Two-Step Planner (`services/planner.py`):**
   - `sarvam-105b` produces a lenient `InterviewPlanDraft` (summary, raw keyterms, topic drafts).
   - Python code deterministically sanitizes keyterms (strip, `1..64` chars, dedupe, max 50), slugs/deduplicates topic IDs, balances topic `target_minutes` to fit `target_duration_min`, injects server-owned `brief_id`, `candidate_name` (falling back to `"Candidate"`), `target_duration_min`, and `past_mistakes=[]`, and validates the final strict `InterviewBrief`.
5. **Reusable Frontend Primitives (`apps/web`):**
   - `PdfUploadDropzone` (used for both Resume PDF and JD PDF uploads, with explicit DPDP storage/processing consent checkbox)
   - `StatusChip` (consistent status badges + error callouts)
   - `usePollingResource` (conditional TanStack Query polling every `2s` while in-progress, stopping immediately on terminal status, `401`/`404`, or after a `3 min` safety cap, and invalidating parent list queries on completion).

## Data Model (PostgreSQL via SQLAlchemy + Alembic)

All three tables reference Better Auth's `user.id` (`Text`, `ON DELETE CASCADE`) using a lightweight `Table("user", Base.metadata, Column("id", Text, primary_key=True))` metadata stub excluded by our existing `BETTER_AUTH_TABLES` `alembic_include_name`/`alembic_include_object` guards.

All models use Python-side UTC timestamps (`default=_utcnow`, `onupdate=_utcnow`) so `updated_at` advances cleanly without async post-commit refresh traps, and strip NUL (`\x00`) and lone UTF-16 surrogates from all text before DB writes. Every table carries one composite index `(user_id, created_at DESC)` (no redundant standalone `user_id` index).

### `resumes`
| Column | Type | Notes |
|---|---|---|
| `id` | `UUID` PK | Generated in Python (`uuid4`) |
| `user_id` | `Text` FK → `user.id` | `ON DELETE CASCADE` |
| `source_type` | `String(20)` | `"pdf"` \| `"demo"` |
| `demo_preset_id` | `String(64)` nullable | Set for `"demo"` rows to enable idempotent preset reuse |
| `original_filename` | `String(255)` nullable | Sanitized display filename |
| `gcs_key` | `String(512)` nullable | `resumes/{user_id}/{id}.pdf` (null for demo) |
| `file_size_bytes` | `Integer` nullable | Validated PDF byte length |
| `status` | `String(32)` | `queued` \| `processing` \| `ready` \| `failed` |
| `error_message` | `Text` nullable | Safe user-facing failure message |
| `extracted_json` | `JSONB` nullable | Validated `ExtractedResume` JSON |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | Python UTC defaults + `onupdate`, composite index `(user_id, created_at DESC)` |

### `job_descriptions`
| Column | Type | Notes |
|---|---|---|
| `id` | `UUID` PK | Generated in Python (`uuid4`) |
| `user_id` | `Text` FK → `user.id` | `ON DELETE CASCADE` |
| `source_type` | `String(20)` | `"url"` \| `"pdf"` \| `"text"` \| `"demo"` |
| `demo_preset_id` | `String(64)` nullable | Set for `"demo"` rows to enable idempotent preset reuse |
| `source_url` | `String(2048)` nullable | Original URL for `"url"` mode |
| `raw_text` | `Text` nullable | Pasted JD text or Firecrawl-scraped Markdown (capped at `40_000` chars) |
| `original_filename` | `String(255)` nullable | Sanitized filename for `"pdf"` mode |
| `gcs_key` | `String(512)` nullable | `job-descriptions/{user_id}/{id}.pdf` (stored permanently for `"pdf"`) |
| `file_size_bytes` | `Integer` nullable | Validated PDF byte length |
| `status` | `String(32)` | `queued` \| `processing` \| `ready` \| `failed` |
| `error_message` | `Text` nullable | Safe user-facing failure message |
| `extracted_json` | `JSONB` nullable | Validated `ExtractedJobDescription` JSON |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | Python UTC defaults + `onupdate`, composite index `(user_id, created_at DESC)` |

### `interviews`
| Column | Type | Notes |
|---|---|---|
| `id` | `UUID` PK | Generated in Python (`uuid4`) |
| `user_id` | `Text` FK → `user.id` | `ON DELETE CASCADE` |
| `resume_id` | `UUID` FK → `resumes.id` nullable | `ON DELETE SET NULL` (preserves historical interviews if resume is deleted) |
| `job_description_id` | `UUID` FK → `job_descriptions.id` nullable | `ON DELETE SET NULL` |
| `role_title` | `String(255)` `NOT NULL` | Denormalized from extracted JD (fallback `"Software Engineer"`, truncated to `255`) |
| `company_name` | `String(255)` nullable | Denormalized from extracted JD (truncated to `255`) |
| `target_duration_min` | `Integer` | Default `15` (allowed `10..45`) |
| `status` | `String(32)` | `queued` \| `generating_plan` \| `ready` \| `failed` |
| `error_message` | `Text` nullable | Safe user-facing failure message |
| `interview_plan_json` | `JSONB` nullable | Validated `InterviewBrief` JSON |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | Python UTC defaults + `onupdate`, composite index `(user_id, created_at DESC)` |

## REST API Endpoints (`apps/api`)

All routes require `CurrentUserDep` (Better Auth `EdDSA` Bearer JWT) and strictly filter by `user_id == current_user.user_id` (returning `404` for missing or non-owned IDs).

**Shared operational rules across all mutation endpoints:**
- **Commit-then-enqueue:** Commit the `queued` DB row *before* enqueuing in ARQ. If Redis enqueue fails, update the row to `failed`, commit, and return `503 SERVICE_UNAVAILABLE`.
- **Per-user active-job cap:** Reject new background jobs with `429 TOO_MANY_REQUESTS` if the user already has `>= 3` in-progress jobs across `resumes`, `job_descriptions`, and `interviews`.
- **GCS-first deletion:** On `DELETE`, delete the bucket object *first* (ignoring `404 NotFound`); if bucket deletion fails for any other reason, keep the DB row and return `503` so files are never orphaned silently.
- **Lightweight list DTOs:** `GET` collection endpoints omit `extracted_json`, `raw_text`, and `interview_plan_json`, returning compact summary metadata (display title/name, status, timestamps); full payloads are returned by `GET .../{id}`.

### Resumes
- `POST /api/resumes` (`multipart/form-data`: `file`) → validates PDF, uploads to `resumes/{user_id}/{id}.pdf`, commits `queued` row (cleaning up GCS object if DB commit fails), enqueues `extract_resume_job`, returns **`202 Accepted`**.
- `GET /api/resumes` → lists lightweight resume summaries ordered by `created_at DESC`.
- `GET /api/resumes/{id}` → returns full resume detail including `status`, `error_message`, and `extracted_json`.
- `DELETE /api/resumes/{id}` → deletes bucket object first, then DB row (`204 No Content`).

### Job Descriptions
- `POST /api/job-descriptions` (`application/json`: `{ source_type: "url", source_url }` or `{ source_type: "text", raw_text }`) → validates URL via route/service raising **`APIError(422, code="UNSUPPORTED_URL", message=...)`** directly (so the exact LinkedIn error text reaches the client!) or validates text (`50..40_000` chars), commits `queued` row, enqueues `extract_job_description_job`, returns **`202 Accepted`**.
- `POST /api/job-descriptions/upload` (`multipart/form-data`: `file`) → validates PDF, uploads to `job-descriptions/{user_id}/{id}.pdf`, commits `queued` row, enqueues `extract_job_description_job`, returns **`202 Accepted`**.
- `GET /api/job-descriptions` → lists lightweight JD summaries ordered by `created_at DESC`.
- `GET /api/job-descriptions/{id}` → returns full JD detail including `status`, `error_message`, and `extracted_json`.
- `DELETE /api/job-descriptions/{id}` → deletes bucket object first (if `"pdf"`), then DB row (`204 No Content`).

### Demo Presets
- `GET /api/demo/presets` → lists available presets (`fullstack_ai`, `backend_swe`) with titles & short descriptions.
- `POST /api/demo/presets/{preset_id}` → idempotently returns (or creates once per user + preset) a `ready` Resume + `ready` JobDescription (`source_type="demo"`, `demo_preset_id=preset_id`) and returns **`200 OK` / `201 Created`** `{ resume, job_description }`.

### Interviews (Plan Generation & Preview)
- `POST /api/interviews` (`application/json`: `{ resume_id, job_description_id, target_duration_min }`) → verifies both records belong to the user and are `ready` (`409 Conflict` if not ready), commits `queued` row, enqueues `generate_interview_plan_job`, returns **`202 Accepted`**. (Also used directly by the UI's "Retry Plan Generation" button on a failed interview.)
- `GET /api/interviews` → lists lightweight interview summaries ordered by `created_at DESC`.
- `GET /api/interviews/{id}` → returns full interview detail including `status`, `error_message`, linked IDs, and `interview_plan_json` (`InterviewBrief`) when `ready`.
- `DELETE /api/interviews/{id}` → deletes interview row (`204 No Content`).

## Background Worker (`apps/api/src/caliber_api/worker.py`)

Run locally with:
```bash
uv run --package caliber-api arq caliber_api.worker.WorkerSettings
```

- **Configuration:** `redis_settings = RedisSettings.from_dsn(get_settings().redis_url)`, `job_timeout = 180`, `max_tries = 2`, `keep_result = 0` (prevents failed-job exceptions/PII from lingering in Redis).
- **`on_startup` / `on_shutdown`:** creates/disposes async SQLAlchemy engine/session factory, `ObjectStorage` (calling `await storage.ensure_bucket()`), `AsyncSarvamAI`, and `AsyncFirecrawl`.
- **Short DB sessions + conditional updates:** Never hold a DB session open across external HTTP/GCS calls.
  1. Session 1: conditional `UPDATE ... SET status = 'processing' WHERE id = :id AND status IN ('queued', 'processing') RETURNING ...` (allows retries to reclaim `processing` rows, and exits cleanly if the row was deleted or already `ready`).
  2. External I/O wrapped in `async with asyncio.timeout(150):` (below `job_timeout=180` so timeouts are caught cleanly instead of leaving rows stuck on `CancelledError`).
  3. Session 2: conditional `UPDATE ... WHERE id = :id` persisting `extracted_json`/`interview_plan_json` + `status = 'ready'` (cleanly no-ops if user deleted the row mid-job, avoiding `StaleDataError`).
- **Explicit Retry vs Failure:**
  - `NonRetryableExtractionError` (invalid/non-resume PDF, Firecrawl 403/404/stub `<200` chars, deleted linked resume/JD while queued) → immediately mark `failed` with a clear user-facing message and return.
  - Transient errors (`TimeoutError`, network errors, 429/5xx) → if `ctx["job_try"] < max_tries`, `raise Retry(defer=10 * ctx["job_try"])`; otherwise mark row `failed` and return.
- **Stuck-Row Sweeper (`cron_jobs`):** `reap_stale_jobs` runs every 5 minutes and marks any `resumes`, `job_descriptions`, or `interviews` row in an in-progress status with `updated_at < now() - 10 min` as `failed` ("Processing timed out. Please try again.").
- **API resilience at boot:** FastAPI does **not** crash on startup if Redis or `fake-gcs-server` is momentarily unreachable; lazy/bounded-timeout (`2s`) connections degrade cleanly to `503 SERVICE_UNAVAILABLE` on routes that require them.

## Web App UI (`apps/web`)

1. **Dashboard (`/dashboard`):**
   - Replaces the "Resume & Job Description — Coming soon" placeholder with an active **"New Mock Interview"** CTA linking to `/interviews/new`, plus a **Recent Interviews** list showing role, company, status chip, duration, and link to `/interviews/[id]`.
2. **New Interview Setup (`/interviews/new` — server-guarded):**
   - **Quick Demo Bar:** One-click buttons for **"Demo: Full-Stack + AI Engineer"** and **"Demo: Backend Software Engineer"** calling `POST /api/demo/presets/{preset_id}`, invalidating list caches, selecting both populated records, and unlocking **"Generate Interview Plan"**.
   - **Step 1 — Resume:** Reusable `PdfUploadDropzone` (with explicit consent checkbox) + selector for previously uploaded resumes, live `usePollingResource` polling (`Queued → Extracting → Ready`), and a compact read-only summary card (name, recent roles, key skills).
   - **Step 2 — Job Description:** 3 tabs (**Job URL**, **Upload PDF**, **Paste Text**):
     - **Job URL tab:** React Hook Form + Zod rejects `linkedin.com` / `*.linkedin.com` / `lnkd.in` (including trailing-dot variants) immediately with *"LinkedIn job links can't be extracted automatically — please copy-paste the job description text or upload a PDF instead."*
     - **Upload PDF tab:** reuses `PdfUploadDropzone` (with `120s` Axios upload timeout).
     - **Paste Text tab:** multiline textarea (`50..40,000` chars).
     - Selector for previously extracted JDs + live `usePollingResource` polling + compact read-only summary card (role, company, required skills).
   - **Step 3 — Duration & Generate:** Duration selector (`15 / 20 / 30 min`) + **"Generate Interview Plan"** button (enabled once both Resume and JD are `ready`) → calls `POST /api/interviews`, invalidates interview list cache, and navigates to `/interviews/[id]`.
3. **Interview Plan Preview (`/interviews/[id]` — server-guarded):**
   - Polls `GET /api/interviews/{id}` via `usePollingResource` while `queued` / `generating_plan`.
   - If `failed`, shows the safe error message and a **"Retry Plan Generation"** button that re-posts `POST /api/interviews` with the same `resume_id`, `job_description_id`, and `target_duration_min` (when both remain available).
   - When `ready`, displays the full `InterviewBrief`: candidate summary, role & company context, target duration, STT keyterm chips, ordered **Topic Cards** (category badge, target minutes, opening question preview, concepts to probe), and a disabled Module 4 CTA (**"Start Live Voice Interview — Coming in Module 4"**).

## Security, Privacy & DPDP Guardrails

- **No cross-user access (IDOR):** Every `GET`/`DELETE` and `POST /api/interviews` enforces `user_id == current_user.user_id`.
- **Upload safety:** `11 MiB` early body limit (`413` JSON envelope w/ CORS), strict `10 MiB` PDF cap, `%PDF-` magic byte verification, sanitized filenames, server-generated UUID GCS keys.
- **URL & prompt safety:** Reject non-`http(s)` schemes, IP literals, dotless hosts, and LinkedIn variants (including trailing dots) in both UI and backend (`APIError(422)`). Delimit scraped JD and resume text as untrusted data in LLM prompts.
- **DPDP privacy hygiene:** Explicit upload consent checkbox; GCS-first deletion; `keep_result=0` on ARQ; `hide_input_in_errors=True` on Pydantic models; users can delete individual resumes, JDs, and interviews (note: deleting a resume keeps past interviews via `SET NULL`; deleting an interview removes its derived `interview_plan_json`). Before onboarding real external users in production, complete formal DPDP/processor review covering Sarvam AI and Firecrawl.

## Testing & Verification Strategy

- **Fast offline unit tests:** schemas, `pydantic_to_doc_ai_schema`, PDF/URL validators, mocked Sarvam/Firecrawl/planner services, worker retry/timeout/stale-row logic.
- **Real PostgreSQL integration tests (separate test DB/schema with stub Better Auth `user` table):** proves real FK cascades (`ON DELETE CASCADE` / `SET NULL`), JSONB round-trips, ownership `404` isolation, per-user concurrency caps (`429`), and conditional `UPDATE`s.
- **Emulator integration tests (`@pytest.mark.emulator`):** round-trips `ObjectStorage` against live Docker `fake-gcs-server`.
- **Opt-in live AI tests (`@pytest.mark.live`):** exercises live Sarvam Document AI, Firecrawl, and `sarvam-105b`.

```bash
# Infrastructure
docker compose up -d --wait postgres redis fake-gcs-server

# Migrations & Alembic drift check
uv run --package caliber-api alembic -c apps/api/alembic.ini upgrade head
uv run --package caliber-api alembic -c apps/api/alembic.ini check

# Tests & lint across all 3 Python packages
uv run --package caliber-shared pytest packages/caliber-shared/tests -v
uv run --package caliber-api pytest apps/api/tests -v
uv run --package caliber-agent pytest apps/agent/tests -m "not live" -v
uv run ruff check packages/caliber-shared apps/api apps/agent
uv run ruff format --check packages/caliber-shared apps/api apps/agent

# Web typecheck, lint & build
pnpm --filter web typecheck && pnpm --filter web lint && pnpm --filter web build
```
