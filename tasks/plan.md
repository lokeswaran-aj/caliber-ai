# Implementation Plan: Resume, Job Description & Interview Plan Intake (Module 3)

Source spec: [spec/SPEC-resume-jd-intake.md](../spec/SPEC-resume-jd-intake.md)  
Previous module: Module 2 (`web-auth-foundation`) shipped & pushed at `6413030`.  
Reviewed by: Claude Opus 5.6 (`xhigh`) — all 10 critical findings, important improvements, and task-split refinements incorporated below.

## Working Cadence (Strict One-Task-At-A-Time Gate)

Per user agreement, Module 3 is executed **strictly one task at a time**:
1. Implement the current task cleanly and run all its unit/integration tests + lint/build checks.
2. Present a clear summary of files created/changed, how they work, and verification results so the user can review the code.
3. **Wait for explicit user go-ahead** before committing and starting the next task.

## Overview

Build Caliber AI's asynchronous Resume + Job Description intake and dynamic Interview Plan (`InterviewBrief`) generation pipeline using:
- **Local Infra:** `fsouza/fake-gcs-server` (`-scheme http`, volume at `/storage`) + `redis:7-alpine` + `arq` background worker (`keep_result=0`, `reap_stale_jobs` cron).
- **Shared Package (`packages/caliber-shared`):** Single Pydantic source of truth (`ExtractedResume`, `ExtractedJobDescription`, `InterviewPlanDraft`, `InterviewBrief`, `none_to_empty_list` coercion, `hide_input_in_errors=True`), Sarvam Doc AI schema converter, and explicit-endpoint async `ObjectStorage` (`bucket.blob()` + `asyncio.to_thread`).
- **Generic Backend Pipeline (`apps/api`):** Symmetrical PDF validation/storage, early `11 MiB` body limit (`413` JSON envelope), non-blocking `AsyncSarvamAI` (`extract_pdf_to_model` & `extract_text_to_model`), `AsyncFirecrawl` URL scraper (with `APIError(422)` LinkedIn rejection & status/stub checks), two-step `InterviewPlanDraft` → `InterviewBrief` planner, idempotent demo presets, and `202 Accepted` REST endpoints with commit-then-enqueue ordering and per-user concurrency caps.
- **Web App (`apps/web`):** Reusable upload/consent/status/polling primitives (`usePollingResource`, `PdfUploadDropzone`, `StatusChip`, `120s` upload timeout), idempotent Demo Presets, `/interviews/new` setup page, `/interviews/[id]` Plan Preview page, and updated `/dashboard`.

## Architecture Decisions

- **Sarvam Document AI `extract` over `parse + 105B` for PDFs (benchmarked on 5 real resumes across 4 layouts):** Single-call PDF → structured JSON (`5–11s`, no base64 icon bloat), using `AsyncSarvamAI` + `idempotency_key` identically for Resume PDFs and JD PDFs.
- **Lenient extraction contracts + explicit usable-content check:** Because Sarvam Document AI returns `null` for absent fields, extracted lists coerce `None → []` via a shared `BeforeValidator` and extracted scalars are optional (`str | None = None`), followed by an explicit minimum-content validation step.
- **`sarvam-105b` with `response_format={"type": "json_object"}` + schema-in-prompt + `InterviewPlanDraft`:** Avoids `json_schema strict=True` nested-array truncation; enforces explicit `max_tokens=4096`, `reasoning_effort="low"`, `finish_reason="length"` detection, and untrusted-input XML delimiters. The planner outputs a lenient `InterviewPlanDraft`, and Python code deterministically sanitizes keyterms/topic IDs/minutes and injects server-owned `brief_id`/`candidate_name`/`target_duration_min`/`past_mistakes=[]` to build the strict `InterviewBrief`.
- **Three clean domain tables (`resumes`, `job_descriptions`, `interviews`):** Symmetrical Resume & JD flows; both PDFs stored permanently in GCS (`resumes/{user_id}/{id}.pdf`, `job-descriptions/{user_id}/{id}.pdf`); Python-side UTC `updated_at`; composite `(user_id, created_at DESC)` indexes only; lightweight list DTOs omitting large JSONB/`raw_text` payloads.
- **Reliable ARQ worker semantics:** Commit DB row before enqueue (marking `failed` + returning `503` if Redis is down); short DB sessions closed during external I/O; conditional `UPDATE`s reclaiming `processing` on retry and ignoring mid-job deletes; explicit `Retry(defer=...)` for transient failures while `job_try < max_tries`; internal `asyncio.timeout(150)` below `job_timeout=180`; 5-minute `reap_stale_jobs` cron failing rows stuck >10 min; `keep_result=0` to keep exceptions/PII out of Redis.
- **No GCS Signed URLs in Module 3:** Authenticated `multipart/form-data` through FastAPI (`max_body_size = 11 MiB`, Axios `120s` upload timeout) keeps full parity with `fake-gcs-server`.

## Dependency Order & Task List (9 Bite-Sized Tasks)

See [tasks/todo.md](./todo.md) for detailed acceptance criteria, file lists, and verification commands.

### Phase 1: Shared Package, Infrastructure & Database
- [x] **Task 1a** (`1240d0a`): Create `packages/caliber-shared` Pydantic schemas (`brief`, `resume`, `job_description`, `pydantic_to_doc_ai_schema`), wire `[tool.uv.sources]` workspace deps, and re-point `apps/agent/fixtures.py` to `caliber_shared`
- [x] **Task 1b** (`c6ea015`): Add `fake-gcs-server` (`-scheme http`, `/storage`) & `redis:7-alpine` to `docker-compose.yml` + `.env.example`, implement `caliber_shared.storage.ObjectStorage` (explicit `api_endpoint`, `bucket.blob()`, async `to_thread`), and verify live emulator tests
- [x] **Task 2** (`1da0da3`): Extend `apps/api` config (`config.py`), add modular SQLAlchemy `models/` package (`resumes`, `job_descriptions`, `interviews` w/ Python UTC timestamps & composite indexes), generate + apply Alembic migration, verify `alembic check` zero drift, and add real-Postgres test fixture

### Phase 2: Generic Services, ARQ Worker & REST API (`apps/api`)
- [x] **Task 3** (`70212be`): Build generic intake & AI services (`pdf_intake`, `url_validation` raising `APIError(422)`, `sarvam_extract` w/ `AsyncSarvamAI`, `firecrawl_client` w/ `AsyncFirecrawl`, two-step `planner`, idempotent `demo_presets`) + unit tests
- [x] **Task 4** (`82e3493`): Add Redis + ARQ `JobQueue` (resilient startup + early `11 MiB` 413 body limit in `main.py`) & modular `worker/` package (3 jobs + `reap_stale_jobs` cron, short DB sessions, `Retry(defer=...)`, `asyncio.timeout(150)`, `keep_result=0`) + worker tests
- [ ] **Task 5:** Implement authenticated REST routes (`/api/resumes`, `/api/job-descriptions`, `/api/demo/presets`, `/api/interviews`) with commit→enqueue ordering, per-user concurrency cap (`429`), GCS-first delete, lightweight list DTOs, and real-Postgres route tests

### Checkpoint: Backend Pipeline Verified
- [ ] All `caliber-shared`, `caliber-api` (unit + real-Postgres + emulator), and `caliber-agent` tests, `alembic check`, and `ruff` checks pass
- [ ] Local FastAPI + ARQ worker + Redis + `fake-gcs-server` + Postgres verified live

### Phase 3: Web UI, Plan Preview & Live E2E Verification (`apps/web`)
- [ ] **Task 6a:** Build shared frontend intake primitives (`intake-api.ts` w/ `120s` upload timeout, `usePollingResource`, `PdfUploadDropzone` w/ DPDP consent checkbox, `StatusChip`) and the `/interviews/new` page shell + Resume intake flow
- [ ] **Task 6b:** Add Job Description 3-tab intake (URL w/ instant LinkedIn rejection, PDF, Text), idempotent Demo Quick-Fill bar, duration picker, and "Generate Interview Plan" action on `/interviews/new`
- [ ] **Task 7:** Build `/interviews/[id]` Plan Preview page (with failed-state re-post retry), update `/dashboard` with Recent Interviews + New Interview CTA, run full live browser E2E verification, and update `docs/code-map.md` & `README.md`

### Checkpoint: Module 3 (`resume-jd-intake`) Complete
- [ ] All 9 tasks reviewed, tested, and committed individually with user sign-off
- [ ] Full regression sweep passes across `caliber-shared`, `caliber-api`, `caliber-agent`, and `web`
- [ ] Live browser E2E flow verified across Demo Preset, Resume PDF upload, JD URL (Firecrawl), LinkedIn rejection, and Interview Plan Preview

## Risks and Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| ARQ doesn't retry plain exceptions & `job_timeout` raises `CancelledError` stranding rows | High | Explicit `Retry(defer=...)` on transient errors while `job_try < max_tries`; internal `asyncio.timeout(150)` below `job_timeout=180`; 5-min `reap_stale_jobs` cron; retries reclaim `processing` rows. |
| Sarvam Doc AI returns `null` for missing lists/scalars | High | Shared `BeforeValidator` (`None → []`), optional scalars on extraction models, and explicit post-extraction usable-content validation. |
| `STORAGE_EMULATOR_HOST` in `.env` not exported to `os.environ` & `get_blob()` follows `0.0.0.0` | High | Pass `api_endpoint` explicitly via `client_options`, use `AnonymousCredentials`, and always use `bucket.blob()`. |
| Blocking sync SDK calls freeze FastAPI/ARQ event loop | High | Require `AsyncSarvamAI` and `AsyncFirecrawl`, and wrap every `google-cloud-storage` call in `asyncio.to_thread`. |
| Oversized uploads buffered before auth & Axios 10s timeout kills slow PDF uploads | Med | Early `11 MiB` body cap returning `413` JSON envelope w/ CORS; `120s` per-request Axios timeout for PDF uploads. |
| `fake-gcs-server` defaults to HTTPS and persists to `/storage` | Med | Explicit `-scheme http -port 4443` command and volume mount at `/storage` with `/_internal/healthcheck`. |
| Pydantic validator errors flattened by `errors.py` (hiding LinkedIn error copy) | Med | Validate JD URL in route/service raising `APIError(422, code="UNSUPPORTED_URL", message=...)` directly. |
| `sarvam-105b` prompt injection or invalid keyterms/topic IDs | Med | Delimit untrusted text in XML tags; produce lenient `InterviewPlanDraft` and assemble/sanitize strict `InterviewBrief` in Python code. |
| Mid-job row deletion or DB commit/enqueue race | Med | Commit before enqueue (mark `failed` + `503` on enqueue failure); short worker DB sessions with conditional `UPDATE`s; GCS-first delete on `DELETE`. |

## Open Questions

None — Tasks 1a–4 are completed and committed; awaiting go-ahead to begin **Task 5**.
