# Tasks: Resume, Job Description & Interview Plan Intake (Module 3)

> Linked plan: [tasks/plan.md](./plan.md) | Source spec: [spec/SPEC-resume-jd-intake.md](../spec/SPEC-resume-jd-intake.md)
> **Rule:** Implement **one task at a time**, test thoroughly, let the user review, and commit only after explicit user go-ahead.

---

## Task 1a: Create `packages/caliber-shared` Pydantic schemas & re-wire `apps/agent` — Done (`1240d0a`)

**Description:** Create `packages/caliber-shared` registered in root `pyproject.toml` (`members`, `known-first-party`, `testpaths`) and declare `[tool.uv.sources] caliber-shared = { workspace = true }` in `apps/agent/pyproject.toml` (and later `apps/api/pyproject.toml`). Implement:
- `schemas/common.py`: shared `none_to_empty_list` `BeforeValidator`, `strip_unsafe_text` (strips `\x00` and lone UTF-16 surrogates), and `ConfigDict(hide_input_in_errors=True)` base model.
- `schemas/brief.py`: `InterviewBrief`, `InterviewTopic`, `MemoryProbe`, `TopicCategory`, `Keyterm`, plus lenient `InterviewPlanDraft` / `InterviewTopicDraft` for LLM planner output.
- `schemas/resume.py`: `ExtractedResume`, `ResumeBasics`, `ResumeExperience`, `ResumeProject`, `ResumeEducation`, `ResumeSkillGroup` (optional scalars + `None → []` list validators for Sarvam Doc AI compatibility) and `has_usable_content()` check.
- `schemas/job_description.py`: `ExtractedJobDescription` (optional scalars + `None → []` list validators) and `has_usable_content()` check.
- `schemas/doc_ai.py`: `pydantic_to_doc_ai_schema(model_cls)` flattening `$ref`/`$defs`, preserving sibling `description` next to `$ref`, unwrapping `anyOf` nullables, stripping JSON Schema metadata `"title"` (without touching properties named `"title"`), and emitting only `{type, properties, items, description, enum}`.
- Keep `caliber_shared/__init__.py` free of storage imports so `apps/agent` doesn't pull in GCS.
- Update `apps/agent/src/caliber_agent/fixtures.py` to import `InterviewBrief`, `InterviewTopic`, `MemoryProbe`, `TopicCategory`, `Keyterm` from `caliber_shared.schemas.brief`.

**Acceptance criteria:**
- [x] `uv sync --all-packages` resolves cleanly with `caliber-shared` workspace dependency.
- [x] `ExtractedResume` and `ExtractedJobDescription` cleanly accept `null` for missing scalars and missing lists (coercing `null → []`) and enforce `hide_input_in_errors=True`.
- [x] `pydantic_to_doc_ai_schema()` outputs only `{type, properties, items, description, enum}`, preserves sibling descriptions on `$ref` fields, and preserves any object property literally named `"title"`.
- [x] `apps/agent` offline test suite passes 100% with zero regressions.

**Verification:**
- [x] `uv run --package caliber-shared pytest packages/caliber-shared/tests/test_schemas.py -v`
- [x] `uv run --package caliber-agent pytest apps/agent/tests -m "not live" -v`
- [x] `uv run ruff check packages/caliber-shared apps/agent && uv run ruff format --check packages/caliber-shared apps/agent`

**Dependencies:** None

**Files likely touched:**
- `pyproject.toml`
- `uv.lock`
- `packages/caliber-shared/pyproject.toml`
- `packages/caliber-shared/src/caliber_shared/__init__.py`
- `packages/caliber-shared/src/caliber_shared/schemas/__init__.py`
- `packages/caliber-shared/src/caliber_shared/schemas/common.py`
- `packages/caliber-shared/src/caliber_shared/schemas/brief.py`
- `packages/caliber-shared/src/caliber_shared/schemas/resume.py`
- `packages/caliber-shared/src/caliber_shared/schemas/job_description.py`
- `packages/caliber-shared/src/caliber_shared/schemas/doc_ai.py`
- `packages/caliber-shared/tests/test_schemas.py`
- `apps/agent/pyproject.toml`
- `apps/agent/src/caliber_agent/fixtures.py`

**Estimated scope:** Small–Medium

---

## Task 1b: Add `fake-gcs-server` + `redis` Docker infra & async `ObjectStorage` — Done (`c6ea015`)

**Description:** Add `fsouza/fake-gcs-server` (bound to `127.0.0.1:4443`, `command: ["-scheme", "http", "-port", "4443"]`, named volume mounted at `/storage`, `wget` healthcheck against `/_internal/healthcheck`) and `redis:7-alpine` (bound to `127.0.0.1:6379`, `redis-cli ping` healthcheck) to `docker-compose.yml`. Document `GCS_BUCKET_NAME`, `STORAGE_EMULATOR_HOST`, `REDIS_URL`, and `FIRECRAWL_API_KEY` in `.env.example` (appending local defaults to `.env` without modifying existing keys). Add `google-cloud-storage` to `packages/caliber-shared` and implement `caliber_shared/storage.py`:
- `ObjectStorage(bucket_name, api_endpoint=None, project="caliber-local", timeout_sec=10.0)` passing `client_options={"api_endpoint": api_endpoint}` and `AnonymousCredentials()` explicitly when `api_endpoint` is set (never relying on `os.environ`).
- Always use `bucket.blob(key)` (never `bucket.get_blob(key)`) so emulator ports work cleanly.
- Expose async methods (`ensure_bucket`, `upload_bytes`, `download_bytes`, `delete_object`) wrapping sync GCS SDK calls in `asyncio.to_thread` with bounded `timeout` and `retry=None` on startup checks so unreachable storage fails fast.
- Distinguish `NotFound` (`delete_object` returns `False` idempotently) from other storage errors (re-raised cleanly as `StorageError`).

**Acceptance criteria:**
- [x] `docker compose up -d --wait postgres redis fake-gcs-server` brings all 3 services healthy.
- [x] `ObjectStorage` does not rely on `os.environ["STORAGE_EMULATOR_HOST"]` and works via explicit `api_endpoint`.
- [x] Emulator-marked tests (`@pytest.mark.emulator`) prove `ensure_bucket` → `upload_bytes` → `download_bytes` → `delete_object` → idempotent second `delete_object` against live `fake-gcs-server`.
- [x] Unit tests verify error mapping (`NotFound` vs transient `StorageError`).

**Verification:**
- [x] `docker compose up -d --wait postgres redis fake-gcs-server && docker compose ps`
- [x] `uv run --package caliber-shared pytest packages/caliber-shared/tests -v`
- [x] `uv run ruff check packages/caliber-shared && uv run ruff format --check packages/caliber-shared`

**Dependencies:** Task 1a

**Files likely touched:**
- `docker-compose.yml`
- `.env.example`
- `pyproject.toml` (register `emulator` pytest marker)
- `uv.lock`
- `packages/caliber-shared/pyproject.toml`
- `packages/caliber-shared/src/caliber_shared/storage.py`
- `packages/caliber-shared/tests/test_storage.py`

**Estimated scope:** Small (6–7 files)

---

## Task 2: Extend `apps/api` config, add DB models (`resumes`, `job_descriptions`, `interviews`), Alembic migration & real-Postgres test harness — Done (`1da0da3`)

**Description:** Add `caliber-shared` (`[tool.uv.sources] caliber-shared = { workspace = true }`) to `apps/api/pyproject.toml`. Extend `ApiSettings` in `config.py` with `gcs_bucket_name`, `storage_emulator_host`, `redis_url`, `sarvam_api_key`, `firecrawl_api_key`, `max_pdf_upload_bytes` (`10 * 1024 * 1024`), and `max_active_jobs_per_user` (`3`). Create `caliber_api/models/` package (`enums.py`, `common.py`, `resume.py`, `job_description.py`, `interview.py`, `__init__.py`) defining:
- Lightweight Better Auth `user` table stub (`Column("id", Text, primary_key=True)`) on `Base.metadata` (excluded by `BETTER_AUTH_TABLES` Alembic guards).
- `DocumentStatus`, `InterviewStatus`, `ResumeSourceType`, `JobDescriptionSourceType`, `Resume`, `JobDescription`, `Interview` with Python-side UTC timestamps (`default=utcnow`, `onupdate=utcnow`), composite `(user_id, created_at DESC)` indexes (no duplicate standalone `user_id` index), `demo_preset_id` on `resumes`/`job_descriptions`, `NOT NULL` `role_title` on `interviews`, and `ON DELETE CASCADE` / `ON DELETE SET NULL` FKs.
- Import `caliber_api.models` in `apps/api/alembic/env.py`, generate & apply the Alembic migration (`f2873853db53_add_resume_jd_interview_tables.py`), verify `alembic check` zero drift, and set up a dedicated real-Postgres integration test fixture (using an isolated `caliber_ai_test` database with a stub `user` table) so Tasks 2, 4, and 5 verify real FK cascades, JSONB persistence, and ownership isolation.

**Acceptance criteria:**
- [x] `alembic upgrade head` and `alembic check` succeed cleanly with Better Auth's 5 tables untouched.
- [x] Real-Postgres integration tests verify `resumes`, `job_descriptions`, and `interviews` inserts, `updated_at` advancement on async update, `ON DELETE CASCADE` from `user`, `ON DELETE SET NULL` from `resumes`/`job_descriptions` to `interviews`, and JSONB round-trip.
- [x] `test_alembic.py` continues to pass with real FK models registered on `Base.metadata`.

**Verification:**
- [x] `uv run --package caliber-api alembic -c apps/api/alembic.ini upgrade head && uv run --package caliber-api alembic -c apps/api/alembic.ini check`
- [x] `uv run --package caliber-api pytest apps/api/tests -v`
- [x] `uv run ruff check apps/api && uv run ruff format --check apps/api`

**Dependencies:** Task 1b

**Files likely touched:**
- `apps/api/pyproject.toml`
- `uv.lock`
- `apps/api/src/caliber_api/config.py`
- `apps/api/src/caliber_api/models/__init__.py`
- `apps/api/src/caliber_api/models/common.py`
- `apps/api/src/caliber_api/models/enums.py`
- `apps/api/src/caliber_api/models/resume.py`
- `apps/api/src/caliber_api/models/job_description.py`
- `apps/api/src/caliber_api/models/interview.py`
- `apps/api/alembic/env.py`
- `apps/api/alembic/versions/f2873853db53_add_resume_jd_interview_tables.py`
- `apps/api/tests/conftest.py`
- `apps/api/tests/test_alembic.py`
- `apps/api/tests/test_models.py`

**Estimated scope:** Small–Medium

---

## Task 3: Build generic async PDF/URL intake, Sarvam extraction, Firecrawl, two-step planner & demo preset services — Done (`70212be`)

**Description:** Add `sarvamai` and `firecrawl` to `apps/api` via `uv add`. Implement modular services under `apps/api/src/caliber_api/services/`:
- `errors.py`: `ExtractionError`, `NonRetryableExtractionError`, `TransientExtractionError`.
- `pdf_intake.py`: shared `validate_pdf_upload()` (`.pdf`, MIME, `%PDF-` magic header, `<=10 MiB`, sanitized filename `<=255` chars) and `build_document_gcs_key(prefix, user_id, doc_id)`.
- `url_validation.py`: `validate_jd_url(url)` raising `APIError(422, code="UNSUPPORTED_URL", ...)` directly for `linkedin.com` / `*.linkedin.com` / `lnkd.in` (including trailing-dot variants), and `APIError(422, code="INVALID_URL", ...)` for non-`http(s)`, IP literals, dotless hosts, or URLs `>2048` chars.
- `sarvam_extract.py`: generic `SarvamExtractor` using `AsyncSarvamAI`:
  - `extract_pdf_to_model(pdf_bytes, filename, model_cls, instructions, idempotency_key)` — submits/polls Document AI `extract` (`language="en-IN"`, `mode="basic"`, `idempotency_key=...`), handles `completed` & `partially_completed` (checking `has_usable_content()`), raises `NonRetryableExtractionError` vs `TransientExtractionError`.
  - `extract_text_to_model(text, model_cls, system_prompt, ...)` — calls `/v2/chat/completions` (`model="sarvam-105b"`, `max_tokens=4096`, `reasoning_effort="low"`, `response_format={"type": "json_object"}`), embeds JSON schema in prompt, delimits untrusted text with XML tags, rejects `finish_reason == "length"`, strips NUL/surrogates, validates via Pydantic + 1 repair retry.
- `firecrawl_client.py`: `FirecrawlScraper` using `AsyncFirecrawl.scrape(url, formats=["markdown"], only_main_content=True)` checking `metadata.status_code` (`200..299`), failing `403`/4xx or `<200`-char stubs as `NonRetryableExtractionError`, and capping output to `40_000` chars.
- `planner.py`: generates lenient `InterviewPlanDraft` via `extract_text_to_model`, sanitizes keyterms (`<=50`, `1..64` chars, deduped), slugs/deduplicates topic IDs, fits topic minutes to `target_duration_min`, injects server-owned `brief_id`, `candidate_name` (fallback `"Candidate"`), `target_duration_min`, `past_mistakes=[]`, and returns validated `InterviewBrief`.
- `demo_presets.py`: 2 realistic, PII-free presets (`fullstack_ai`, `backend_swe`) returning typed `(ExtractedResume, ExtractedJobDescription)`.

**Acceptance criteria:**
- [x] All Sarvam and Firecrawl calls are genuinely async (no blocking sync I/O on the event loop).
- [x] Both Resume PDF and JD PDF use `extract_pdf_to_model()`; both JD URL/text and planner use `extract_text_to_model()`.
- [x] `validate_jd_url()` raises `APIError(422)` directly for LinkedIn (including trailing-dot / subdomain / `lnkd.in`), IP literals, and dotless hosts.
- [x] `planner.py` guarantees a valid `InterviewBrief` even when raw LLM keyterms exceed 64 chars or topic IDs collide, and balances topic minutes to `target_duration_min`.
- [x] Comprehensive offline unit tests pass (mocked Sarvam/Firecrawl), and live Sarvam/Firecrawl/ARQ flows are verified via local full-stack E2E runs.

**Verification:**
- [x] `uv run --package caliber-api pytest apps/api/tests/test_services.py -m "not live" -v`
- [x] `uv run ruff check apps/api && uv run ruff format --check apps/api`

**Dependencies:** Task 2

**Files likely touched:**
- `apps/api/pyproject.toml`
- `uv.lock`
- `apps/api/src/caliber_api/services/__init__.py`
- `apps/api/src/caliber_api/services/errors.py`
- `apps/api/src/caliber_api/services/pdf_intake.py`
- `apps/api/src/caliber_api/services/url_validation.py`
- `apps/api/src/caliber_api/services/sarvam_extract.py`
- `apps/api/src/caliber_api/services/firecrawl_client.py`
- `apps/api/src/caliber_api/services/planner.py`
- `apps/api/src/caliber_api/services/demo_presets.py`
- `apps/api/tests/test_services.py`

**Estimated scope:** Medium

---

## Task 4: Wire Redis + ARQ job queue, early 413 body guard & modular background worker (`queue.py`, `worker/`) — Done (`82e3493`)

**Description:** Add `arq` to `apps/api` via `uv add`. Implement:
- `caliber_api/queue.py`: `JobQueue` wrapping `ArqRedis` with resilient lazy/short-timeout (`2s`) connection handling (so FastAPI boots cleanly even if Redis is temporarily down, returning `503` on enqueue) and unique job IDs (`enqueue_extract_resume`, `enqueue_extract_job_description`, `enqueue_generate_interview_plan`).
- `caliber_api/main.py` & `errors.py`: wire `ObjectStorage` + `JobQueue` in `lifespan` (no startup crash if Redis/GCS is temporarily down) and add an early `11 MiB` request body limit middleware (inside `CORSMiddleware`) returning our uniform `413 PAYLOAD_TOO_LARGE` JSON error envelope with CORS headers intact.
- `caliber_api/worker/` package (`common.py`, `resume_jobs.py`, `jd_jobs.py`, `plan_jobs.py`, `reaper.py`, `settings.py`, `__init__.py`): `WorkerSettings` (`redis_settings` from `REDIS_URL`, `job_timeout=180`, `max_tries=2`, `keep_result=0`, `on_startup`, `on_shutdown`, `cron_jobs=[cron(reap_stale_jobs, minute={0,5,10,15,20,25,30,35,40,45,50,55})]`) implementing:
  - `extract_resume_job(ctx, resume_id)`
  - `extract_job_description_job(ctx, jd_id)`
  - `generate_interview_plan_job(ctx, interview_id)`
  - `reap_stale_jobs(ctx)` (fails in-progress rows with `updated_at < now() - 10 min`)
- Every job uses short DB sessions (closed during external I/O), conditional `UPDATE`s (reclaiming `processing` on retry; cleanly no-oping if row was deleted mid-job), `async with asyncio.timeout(150):`, explicit `Retry(defer=10 * job_try)` on transient errors while `job_try < max_tries`, and marks `failed` when `job_try >= max_tries` or on `NonRetryableExtractionError` / deleted linked resume or JD.

**Acceptance criteria:**
- [x] FastAPI boots cleanly even when Redis/GCS are offline, and returns `413 PAYLOAD_TOO_LARGE` JSON envelope with CORS headers on >11 MiB requests.
- [x] Worker tests prove: happy paths (`pdf`, `url`, `text`, `plan`), transient error raises `Retry` on try 1 and marks `failed` on try 2, `asyncio.timeout` marks `failed` cleanly, mid-job row deletion exits without `StaleDataError`, deleted linked resume marks interview `failed`, and `reap_stale_jobs` marks old stuck rows `failed`.

**Verification:**
- [x] `uv run --package caliber-api pytest apps/api/tests/test_worker.py apps/api/tests/test_health.py -v`
- [x] `uv run ruff check apps/api && uv run ruff format --check apps/api`

**Dependencies:** Task 3

**Files likely touched:**
- `apps/api/pyproject.toml`
- `uv.lock`
- `apps/api/src/caliber_api/queue.py`
- `apps/api/src/caliber_api/worker/__init__.py`
- `apps/api/src/caliber_api/worker/common.py`
- `apps/api/src/caliber_api/worker/resume_jobs.py`
- `apps/api/src/caliber_api/worker/jd_jobs.py`
- `apps/api/src/caliber_api/worker/plan_jobs.py`
- `apps/api/src/caliber_api/worker/reaper.py`
- `apps/api/src/caliber_api/worker/settings.py`
- `apps/api/src/caliber_api/errors.py`
- `apps/api/src/caliber_api/main.py`
- `apps/api/tests/test_health.py`
- `apps/api/tests/test_worker.py`

**Estimated scope:** Medium

---

## Task 5: Build authenticated REST routes (`/api/resumes`, `/api/job-descriptions`, `/api/demo/presets`, `/api/interviews`) — Done (Slices 1–3)

**Description:** Implement user-scoped FastAPI route modules and compact list vs full detail DTOs:
- `routes/intake_helpers.py`: shared per-user active-job concurrency guard (`>=3` active jobs → `429 TOO_MANY_REQUESTS`), shared commit-then-enqueue helper (marks row `failed` + returns `503` if Redis enqueue fails), shared GCS-first delete helper (keeps DB row + returns `503` if GCS delete fails for any reason other than `NotFound`).
- `routes/resumes.py`: `POST /api/resumes` (`202`), `GET /api/resumes` (lightweight summary list), `GET /api/resumes/{id}` (full detail), `DELETE /api/resumes/{id}` (`204`).
- `routes/job_descriptions.py`: `POST /api/job-descriptions` (`202` for URL/text; LinkedIn returns `422` with exact message), `POST /api/job-descriptions/upload` (`202` for PDF), `GET /api/job-descriptions` (lightweight list), `GET /api/job-descriptions/{id}`, `DELETE /api/job-descriptions/{id}` (`204`).
- `routes/demo.py`: `GET /api/demo/presets`, `POST /api/demo/presets/{preset_id}` (idempotent per user + preset; reuses existing ready demo Resume & JD rows if present).
- `routes/interviews.py`: `POST /api/interviews` (`202`; verifies ownership + `ready` status, `409` otherwise), `GET /api/interviews` (lightweight list), `GET /api/interviews/{id}`, `DELETE /api/interviews/{id}` (`204`).
- Register all routers in `main.py` and write real-Postgres route integration tests covering auth, cross-user `404` isolation, LinkedIn `422` exact error message, bad PDF `422`, concurrency cap `429`, enqueue failure `503` rollback to `failed`, GCS-first delete failure `503`, demo idempotency, and `409` on unready dependencies.

**Acceptance criteria:**
- [x] All endpoints enforce `CurrentUserDep` and strict `user_id` ownership (`404` for another user's ID).
- [x] List endpoints omit `extracted_json`, `raw_text`, and `interview_plan_json`.
- [x] `POST /api/job-descriptions` with a LinkedIn URL returns `422` with `"error.code == 'UNSUPPORTED_URL'"` and the exact user-friendly LinkedIn message.
- [x] `POST /api/demo/presets/fullstack_ai` called twice for the same user returns the same ready Resume & JD IDs (no duplicates).
- [x] Live local smoke test (Postgres + Redis + `fake-gcs-server` + FastAPI + ARQ worker) completes a real end-to-end `202` → `ready` extraction and plan generation.

**Verification:**
- [x] `uv run --package caliber-api pytest apps/api/tests -v`
- [x] `uv run ruff check apps/api && uv run ruff format --check apps/api`
- [x] Live smoke test against running FastAPI + ARQ worker

**Dependencies:** Task 4

**Files likely touched:**
- `apps/api/src/caliber_api/routes/intake_helpers.py`
- `apps/api/src/caliber_api/routes/resumes.py`
- `apps/api/src/caliber_api/routes/job_descriptions.py`
- `apps/api/src/caliber_api/routes/demo.py`
- `apps/api/src/caliber_api/routes/interviews.py`
- `apps/api/src/caliber_api/main.py`
- `apps/api/tests/test_resume_routes.py`
- `apps/api/tests/test_jd_and_demo_routes.py`
- `apps/api/tests/test_interview_routes.py`

**Estimated scope:** Medium

---

## Checkpoint: Backend Pipeline Verified
- [x] All `caliber-shared`, `caliber-api` (unit + real-Postgres + emulator), and `caliber-agent` tests, `alembic check`, and `ruff` checks pass
- [x] Live local API + ARQ worker + Redis + `fake-gcs-server` smoke test verified

---

## Task 6a: Build shared frontend intake primitives & Resume flow on `/interviews/new` (`apps/web`) — Done (`f554a1b`, Slice 1)

**Description:** Create clean, reusable frontend API, polling, and HeroUI v3 components (verified against HeroUI v3 MCP docs):
- `src/lib/intake-api.ts`: typed interfaces (`ResumeSummary`, `ResumeDetail`, `JobDescriptionSummary`, `JobDescriptionDetail`, `InterviewSummary`, `InterviewDetail`, `InterviewBrief`, `DemoPreset`) and Axios calls using `{ timeout: 120_000 }` on PDF uploads (`uploadResume`, `uploadJobDescriptionPdf`).
- `src/hooks/use-polling-resource.ts`: reusable `usePollingResource` wrapping TanStack Query with `refetchInterval: 2000` only while status is in-progress, stopping immediately on terminal status (`ready`/`failed`), `401`/`404` Axios errors, or after `3 minutes` max elapsed polling, and invoking an `onTerminal` callback to invalidate parent list caches cleanly.
- `src/components/intake/pdf-upload-dropzone.tsx`: shared drag-and-drop / file picker component (client-side `.pdf` + `10 MiB` validation + explicit DPDP storage/processing consent checkbox) reused for both Resume PDF and JD PDF uploads.
- `src/components/intake/status-chip.tsx`: consistent HeroUI `Chip` status indicator (`Queued`, `Extracting...`, `Generating Plan...`, `Ready`, `Failed`).
- `src/app/interviews/new/page.tsx` (server-guarded via `getSession()`) + `src/app/interviews/new/resume-section.tsx` + initial `interview-setup-client.tsx` shell wiring Resume PDF upload, existing-resume selector, delete action, live polling, and compact read-only extracted resume summary card.

**Acceptance criteria:**
- [x] PDF uploads use a `120s` Axios timeout while standard JSON calls retain `10s`.
- [x] Upload button stays disabled until the user checks the consent checkbox and selects a valid `.pdf` `<= 10 MiB`.
- [x] `usePollingResource` stops polling on `ready`, `failed`, `401`, `404`, and `3 min` timeout, and invalidates the resumes list query on upload, delete, and terminal transition.
- [x] `pnpm --filter web typecheck`, `lint`, and `build` pass cleanly.

**Verification:**
- [x] `pnpm --filter web typecheck && pnpm --filter web lint && pnpm --filter web build`

**Dependencies:** Task 5

**Files likely touched:**
- `apps/web/src/lib/intake-api.ts`
- `apps/web/src/hooks/use-polling-resource.ts`
- `apps/web/src/components/intake/pdf-upload-dropzone.tsx`
- `apps/web/src/components/intake/status-chip.tsx`
- `apps/web/src/app/interviews/new/page.tsx`
- `apps/web/src/app/interviews/new/resume-section.tsx`
- `apps/web/src/app/interviews/new/interview-setup-client.tsx`

**Estimated scope:** Medium (small focused files)

---

## Task 6b: Add Job Description 3-tab intake, Demo Quick-Fill presets & Generate Plan on `/interviews/new` (`apps/web`) — Done (`557ee53` + Slice 3)

**Description:** Complete `/interviews/new` by adding:
- `src/app/interviews/new/jd-section.tsx`: 3 tabs (**Job URL**, **Upload PDF**, **Paste Text**) + existing-JD selector + delete + live `usePollingResource` polling + read-only extracted JD summary card:
  - **Job URL tab:** React Hook Form + Zod immediately blocks `linkedin.com`, `*.linkedin.com`, and `lnkd.in` (including trailing-dot variants) with *"LinkedIn job links can't be extracted automatically — please copy-paste the job description text or upload a PDF instead."*
  - **Upload PDF tab:** reuses `PdfUploadDropzone`.
  - **Paste Text tab:** multiline textarea (`50..40,000` chars).
- **Demo Quick-Fill Bar** (`src/app/interviews/new/demo-preset-bar.tsx`): buttons for *Full-Stack + AI Engineer* and *Backend Software Engineer* calling `POST /api/demo/presets/{preset_id}`, invalidating resume & JD list caches, and auto-selecting both records.
- **Target duration selector** (`15 / 20 / 30 min`) + **"Generate Interview Plan"** button (enabled once both Resume and JD are `ready`) calling `POST /api/interviews`, invalidating interviews list cache, and routing to `/interviews/[id]`.

**Acceptance criteria:**
- [x] Pasting any LinkedIn URL in the Job URL tab immediately displays the clear validation message client-side without issuing an API call.
- [x] Clicking a Demo Preset populates both Resume and JD summary cards immediately and unlocks "Generate Interview Plan" (and repeated clicks do not create duplicates).
- [x] All 3 JD input modes (URL, PDF, Text) trigger `202` and poll cleanly until `ready` or `failed`.
- [x] `pnpm --filter web typecheck`, `lint`, and `build` pass cleanly.

**Verification:**
- [x] `pnpm --filter web typecheck && pnpm --filter web lint && pnpm --filter web build`

**Dependencies:** Task 6a

**Files likely touched:**
- `apps/web/src/app/interviews/new/demo-preset-bar.tsx`
- `apps/web/src/app/interviews/new/jd-section.tsx`
- `apps/web/src/app/interviews/new/interview-setup-client.tsx`

**Estimated scope:** Small–Medium (3 files)

---

## Task 7: Build `/interviews/[id]` Plan Preview, update `/dashboard`, live E2E verification & docs — Done (Slice 3)

**Description:** Build the server-guarded `/interviews/[id]` Interview Plan Preview page (`apps/web/src/app/interviews/[id]/page.tsx` + `interview-plan-client.tsx`) polling via `usePollingResource` while `queued`/`generating_plan`:
- On `failed`, displays the safe error message and a **"Retry Plan Generation"** button that re-submits `POST /api/interviews` with the same `resume_id`, `job_description_id`, and `target_duration_min` (when both remain available).
- On `ready`, renders the full `InterviewBrief`: candidate summary, role & company context, target duration, STT keyterm chips, ordered Topic Cards (category chip, target minutes, opening question preview, concepts to probe), and a disabled Module 4 CTA ("Start Live Voice Interview — Coming in Module 4").
- Update `/dashboard` (`page.tsx` + `recent-interviews-card.tsx`) replacing the Module 2 "Coming soon" Resume & JD card with an active **"New Mock Interview"** CTA and live **Recent Interviews** list.
- Run live full-stack E2E verification across Demo Preset, real Resume PDF upload, real JD URL (Firecrawl), LinkedIn URL rejection, and Plan Preview (`sarvam-105b`).
- Update `docs/code-map.md` and `README.md` with all Module 3 files, services, and run commands.

**Acceptance criteria:**
- [x] `/interviews/[id]` polls cleanly while generating, handles `failed` with re-post retry, and displays the full structured `InterviewBrief` when `ready`.
- [x] `/dashboard` shows recent interviews with status chips and links cleanly to `/interviews/new` and `/interviews/[id]`.
- [x] Live full-stack E2E flows pass end-to-end across Slices 1–3.
- [x] `docs/code-map.md` and `README.md` reflect all Module 3 additions accurately.

**Verification:**
- [x] Live full-stack E2E tests against Postgres + Redis + `fake-gcs-server` + FastAPI + ARQ worker + Next.js
- [x] Full regression sweep:
  - `uv run --package caliber-shared pytest packages/caliber-shared/tests -v`
  - `uv run --package caliber-api pytest apps/api/tests -m "not live" -v`
  - `uv run --package caliber-agent pytest apps/agent/tests -m "not live" -v`
  - `uv run --package caliber-api alembic -c apps/api/alembic.ini check`
  - `uv run ruff check packages/caliber-shared apps/api apps/agent && uv run ruff format --check packages/caliber-shared apps/api apps/agent`
  - `pnpm --filter web typecheck && pnpm --filter web lint && pnpm --filter web build`

**Dependencies:** Task 6b

**Files likely touched:**
- `apps/web/src/app/interviews/[id]/page.tsx`
- `apps/web/src/app/interviews/[id]/interview-plan-client.tsx`
- `apps/web/src/app/dashboard/page.tsx`
- `apps/web/src/app/dashboard/recent-interviews-card.tsx`
- `docs/code-map.md`
- `README.md`

**Estimated scope:** Medium (4 web files + 2 docs + live E2E verification)

---

## Checkpoint: Module 3 (`resume-jd-intake`) Complete
- [x] Foundation tasks (1a–4) and Vertical Slices 1–3 reviewed, tested, and verified
- [x] Full regression sweep green across `caliber-shared`, `caliber-api`, `caliber-agent`, and `web`
- [x] Ready for Module 4 (`live-interview-room`)
