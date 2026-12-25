# Statement of Intent — Caliber AI

- **Date:** 2026-12-25
- **Status:** Confirmed

## Intent

- **Outcome:** A deployed, real-time English voice technical mock interview platform (**Caliber AI**) grounded in a candidate's resume and job description — featuring calibrated live nudging when stuck, a rich text feedback report paired with the recorded call audio synced to transcript timestamps (plus suggested ideal answers and nudge/stuck counts), and DB-backed memory so retakes probe past mistakes.
- **User:** College students and full-time SWE, AI, and ML engineers globally practicing technical rounds — plus the solo builder learning voice-agent architecture, prompting, and end-to-end engineering as a foundation for a future paid product.
- **Why now:** Sarvam AI Year-End Hackathon (Dec 25–30, 2026 — 5 days), using Sarvam's stack (`saaras:v4`, `sarvam-105b-conversations` / `sarvam-105b`, `bulbul:v4-flash`, plus optional Sarvam Document AI for resume parsing).
- **Success:** A public GitHub repository (with daily commits) and a live GCP-deployed app by Dec 30 where a signed-in user uploads a resume and job description, completes a realistic nudging technical voice round whose call audio is recorded and saved to object storage (GCS on GCP / open-source GCS-compatible bucket locally), reviews the full text report with playable timestamp-synced audio, ideal answers, and struggle metrics, and sees round 2 actively check mistakes remembered from round 1 — *while the builder clearly understands where every feature lives and how the agent and prompts work*.
- **Constraint:** Solo builder in 5 days; all code is generated in small, comprehensible slices with clear feature maps (never opaque thousand-line dumps) using the chosen stack:
  - **Frontend:** Next.js (TypeScript), Tailwind CSS, HeroUI, Zustand, Better Auth (`pnpm`)
  - **Backend API:** FastAPI, SQLAlchemy, PostgreSQL, Redis (`uv`)
  - **Voice Agent:** Python LiveKit Agents with Sarvam STT/LLM/TTS (`uv`)
  - **Storage & Infra:** Docker (with local GCS-compatible bucket), deployed on GCP (GCS + GCP compute/DB)
- **Out of scope (V1):** Billing/payments, non-English languages, camera/video, recruiter/admin portals, multi-round hiring pipelines.
- **Stretch goals (only after core V1 ships):**
  - Live DSA code editor round
  - Expressive post-interview audio debrief using `bulbul:v4-pro`
