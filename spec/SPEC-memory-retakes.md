# Spec: Cross-Session Memory & Retakes — V1

- **Module ID:** `memory-retakes` (from [capability-map.md](./capability-map.md))
- **Status:** Approved
- **Depends on:** Module 1 (`voice-agent`), Module 2 (`web-auth-foundation`), Module 3 (`resume-jd-intake`), Module 4 (`live-interview-room`), Module 5 (`recording-and-report`)

## Objective

Close the cross-interview learning loop so Caliber AI remembers where a candidate struggled in earlier mock rounds, weaves those gaps naturally into follow-up interviews, tracks resolution when mastery is demonstrated, and gives candidates a one-click Retake flow plus a clear mistake-progress view:

1. **Persistent cross-session memory (`user_memories`):** Store concrete technical gaps (`topic`, `past_mistake`, `expected_mastery`, `status`, `occurrence_count`, source/resolved interview links) scoped to each authenticated user.
2. **Post-call mistake extraction & automatic resolution:** Extend the existing `deepseekv4.1-flash-1214` report evaluation pass (`evaluate_interview_job`) to return structured `extracted_memories` and `memory_resolutions` in the same LLM call, then apply deterministic Python guardrails (requiring actual topic coverage + score >= 4 + zero stuck moments before marking a past mistake resolved) and persist updates atomically in the same DB transaction as the ready `InterviewReport`.
3. **Round 2+ planner injection:** When generating an `InterviewBrief` in `generate_interview_plan_job`, load the user's top active memories and inject 1–2 `memory_probe` topics + matching `past_mistakes` entries into `InterviewBrief` (with a deterministic Python fallback if the LLM omits them). The live voice interviewer (`apps/agent`) matches each `memory_probe` topic by `memory_id` (or title) to probe naturally without lecturing upfront.
4. **One-click Retake & mistake-progress UI:** Add `POST /api/interviews/{id}/retake` (creating Round `N+1` linked via `parent_interview_id` and `round_number`) and `/api/memories` CRUD endpoints (`GET`, `PATCH`, `DELETE`). Surface a **Retake interview** CTA and **Memory impact** summary on `/interviews/[id]/report`, score deltas vs. the parent round, and an editorial **Interview memory** progress ledger on `/dashboard`.

## Architecture & Interfaces

### 1. Database Changes (`apps/api` + Alembic)

New enum `MemoryStatus`: `active | resolved | dismissed`.

- **`user_memories`**:
  - `id` (UUID PK)
  - `user_id` (Text FK -> `user.id` ON DELETE CASCADE)
  - `source_interview_id` (UUID FK -> `interviews.id` ON DELETE SET NULL, nullable)
  - `resolved_interview_id` (UUID FK -> `interviews.id` ON DELETE SET NULL, nullable)
  - `last_seen_interview_id` (UUID FK -> `interviews.id` ON DELETE SET NULL, nullable)
  - `topic` (String 160, NOT NULL)
  - `normalized_topic` (String 160, NOT NULL)
  - `past_mistake` (Text, NOT NULL)
  - `expected_mastery` (Text, NOT NULL)
  - `status` (String 32, NOT NULL, default `active`)
  - `occurrence_count` (Integer, NOT NULL, default `1`)
  - `last_seen_at` (DateTime TZ, NOT NULL)
  - `resolved_at` (DateTime TZ, nullable)
  - `created_at`, `updated_at` (DateTime TZ, NOT NULL)
  - Indexes: `(user_id, status, updated_at DESC)`, `(source_interview_id)`, `(resolved_interview_id)`.

- **`interviews` additions**:
  - `parent_interview_id` (UUID FK -> `interviews.id` ON DELETE SET NULL, nullable, indexed)
  - `round_number` (Integer, NOT NULL, server_default `1`)

### 2. Shared Schemas (`packages/caliber-shared`)

- `InterviewTopic` & `MemoryProbe`: optional `memory_id: OptionalText = None` for deterministic memory-to-topic linkage.
- `InterviewReportData` / `InterviewReportDraft`: optional `extracted_memories: list[MemoryFinding]` and `memory_resolutions: list[MemoryResolution]` (defaults to empty list for full backward compatibility with stored Module 5 reports).

### 3. Candidate Endpoints (`CurrentUserDep`, owner-scoped)

- **`GET /api/memories`**: Lists user memories (optional `status` filter) with active/resolved/dismissed counts and joined role titles for source/resolved interviews.
- **`PATCH /api/memories/{memory_id}`**: Transitions memory status between `active`, `resolved`, and `dismissed`.
- **`DELETE /api/memories/{memory_id}`**: Permanently deletes a user memory (`204 No Content`).
- **`POST /api/interviews/{interview_id}/retake`**: Creates Round `N+1` from a completed interview's ready Resume + JD, enforces active job limits, and enqueues `generate_interview_plan_job` (`202 Accepted`).
- **`GET /api/interviews`**, **`GET /api/interviews/{id}`**, **`GET /api/interviews/{id}/report`**: Include `round_number`, `parent_interview_id`, and (on report) `can_retake`, `parent_score`, and `memory_updates`.

### 4. Web App (`apps/web`)

- **Report Page (`/interviews/[id]/report`):** Primary **Retake interview** CTA, `Round N` badge + score delta vs. parent round, and left-ruled `--from-memory` summary of resolved and newly recorded gaps.
- **Dashboard (`/dashboard`):** Flat hairline **Interview memory** progress ledger with active/resolved counts, filter tabs (`Active`, `Resolved`, `All`), inline resolve/dismiss/restore/delete actions, and Round badge + Retake quick action on completed interviews.
- **Pre-Call Lobby (`/interviews/[id]`):** Displays `Round N` metadata while strictly preserving the blind-interview invariant (no topics or memory prompts leaked pre-call).

## Boundaries

- **Always:** Keep `apps/agent` free of direct DB access; preserve the blind-interview invariant pre-call; deduplicate recurring memories per user; make report-retry memory sync idempotent; keep all memory endpoints owner-scoped.
- **Never:** Mark a memory resolved when its `memory_probe` topic was uncovered, scored <= 3, or had `stuck_count > 0`; extract mistakes from uncovered topics; expose other users' memories.

## Success Criteria

1. Completing an eligible interview extracts up to 3 concrete technical mistakes into `user_memories` (deduplicated against existing active memories).
2. Creating a Round 2 retake (or any subsequent interview) injects active memories as `memory_probe` topics and `past_mistakes` into `InterviewBrief`, and the voice agent receives the `Remembered Past Mistake` instructions.
3. Completing Round 2 with strong mastery (`score >= 4`, `stuck_count == 0`) on a probed memory automatically resolves that `user_memories` row and displays the resolution on both the report page and dashboard.
4. Users can view, filter, mark resolved, dismiss, restore, or delete their memories, and launch a 1-click Retake from any completed report or dashboard row.
5. All shared, API, agent, and web tests, typecheck, lint, build, and Alembic upgrade/downgrade/check pass cleanly.
