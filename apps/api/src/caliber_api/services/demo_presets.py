"""PII-free demo quick-fill presets for instant Resume + JD setup."""

from __future__ import annotations

from dataclasses import dataclass

from caliber_shared.schemas import (
    ExtractedJobDescription,
    ExtractedResume,
    ResumeBasics,
    ResumeEducation,
    ResumeExperience,
    ResumeProject,
    ResumeSkillGroup,
)


@dataclass(frozen=True, slots=True)
class DemoPresetDefinition:
    """Pre-extracted, ready-to-use Resume + JobDescription pair for quick demos."""

    preset_id: str
    label: str
    role_title: str
    company_name: str
    description: str
    resume: ExtractedResume
    job_description: ExtractedJobDescription


_PRESETS: dict[str, DemoPresetDefinition] = {
    "fullstack_ai": DemoPresetDefinition(
        preset_id="fullstack_ai",
        label="Full-Stack + AI Engineer",
        role_title="Full-Stack + AI Engineer",
        company_name="VayuGrid AI",
        description=(
            "3-year full-stack & voice AI engineer (Next.js, TypeScript, FastAPI, LiveKit) "
            "matched to a 0-to-1 AI agent product role."
        ),
        resume=ExtractedResume(
            basics=ResumeBasics(
                full_name="Aarav Sharma",
                headline="Full-Stack & Applied AI Engineer",
                location="Bengaluru, India",
                summary=(
                    "Full-stack software engineer with 3+ years of experience building low-latency "
                    "Next.js, TypeScript, FastAPI, PostgreSQL, and real-time voice/chat AI apps."
                ),
                links=["github.com/aarav-demo"],
            ),
            experience=[
                ResumeExperience(
                    company="VaniFlow Labs",
                    role="Software Engineer II (Full-Stack & AI)",
                    location="Bengaluru",
                    start_date="Jul 2023",
                    end_date="Present",
                    highlights=[
                        (
                            "Built a real-time voice support platform using LiveKit Agents, "
                            "FastAPI, and Redis queues handling 2,500+ daily concurrent sessions."
                        ),
                        (
                            "Decoupled post-call transcript persistence and LLM grading into "
                            "idempotent ARQ background workers, cutting p95 API latency from "
                            "1.8s to 140ms."
                        ),
                        (
                            "Shipped a Next.js App Router dashboard with TanStack Query polling, "
                            "SSE live updates, and accessible WCAG AA forms."
                        ),
                    ],
                ),
                ResumeExperience(
                    company="KiteStack Systems",
                    role="Software Engineer",
                    location="Bengaluru",
                    start_date="Jun 2022",
                    end_date="Jun 2023",
                    highlights=[
                        (
                            "Designed PostgreSQL composite indexes and keyset pagination for a "
                            "12M-row analytics table, reducing query time by 78%."
                        ),
                        (
                            "Implemented webhook ingestion with PostgreSQL UNIQUE idempotency "
                            "constraints and dead-letter retry workflows."
                        ),
                    ],
                ),
            ],
            projects=[
                ResumeProject(
                    name="EvalPulse — Agent Latency & Quality Profiler",
                    role_or_context="Open-source side project",
                    technologies=["Python", "FastAPI", "Next.js", "PostgreSQL", "Redis"],
                    highlights=[
                        (
                            "Built an end-to-end turn-latency waterfall capturing STT, LLM TTFT, "
                            "and TTS synthesis delays across voice sessions."
                        ),
                    ],
                )
            ],
            education=[
                ResumeEducation(
                    institution="NIT Surathkal",
                    degree="B.Tech in Computer Science and Engineering",
                    start_date="2018",
                    end_date="2022",
                    gpa_or_score="8.7 / 10",
                )
            ],
            skills=[
                ResumeSkillGroup(
                    category="Languages",
                    items=["TypeScript", "Python", "SQL"],
                ),
                ResumeSkillGroup(
                    category="Frontend",
                    items=["Next.js", "React", "Tailwind CSS", "TanStack Query"],
                ),
                ResumeSkillGroup(
                    category="Backend & Data",
                    items=["FastAPI", "PostgreSQL", "SQLAlchemy", "Redis", "ARQ", "Docker"],
                ),
                ResumeSkillGroup(
                    category="AI & Real-Time",
                    items=["LiveKit Agents", "WebRTC", "LangGraph", "SSE", "WebSockets"],
                ),
            ],
            achievements=[
                "Winner, Bengaluru GenAI Systems Hackathon 2024 (Real-Time Voice Track).",
            ],
        ),
        job_description=ExtractedJobDescription(
            role_title="Full-Stack + AI Engineer",
            company_name="VayuGrid AI",
            company_summary=(
                "GenAI startup building 0-to-1 sovereign AI models, voice agents, and "
                "developer platforms designed to scale to millions of users."
            ),
            location="Bengaluru, India (On-site)",
            experience_level="2-5 years",
            employment_type="Full-time",
            role_summary=(
                "Own end-to-end product experiences across TypeScript/Next.js frontends, "
                "Python/FastAPI backends, asynchronous AI pipelines, and real-time voice agents."
            ),
            responsibilities=[
                (
                    "Architect and ship 0-to-1 full-stack AI workflows combining React/Next.js "
                    "UIs with async Python APIs and background worker queues."
                ),
                (
                    "Optimize end-to-end latency and reliability for streaming LLM, STT, and "
                    "TTS pipelines under burst concurrency."
                ),
                (
                    "Design clean PostgreSQL schemas, Redis caching strategies, and resilient "
                    "job retries for long-running document and evaluation tasks."
                ),
                (
                    "Collaborate closely with ML researchers to turn model capabilities into "
                    "polished, observable production systems."
                ),
            ],
            required_skills=[
                "TypeScript",
                "React / Next.js",
                "Python",
                "FastAPI",
                "PostgreSQL",
                "Redis",
                "Async background workers",
                "REST API & streaming architecture",
            ],
            preferred_skills=[
                "LiveKit or WebRTC real-time audio",
                "Structured LLM extraction and evaluation pipelines",
                "Docker & GCP Cloud Run deployments",
            ],
            tech_stack=[
                "Next.js",
                "TypeScript",
                "Python",
                "FastAPI",
                "PostgreSQL",
                "Redis",
                "LiveKit",
                "WebRTC",
                "SSE",
                "Docker",
            ],
            interview_focus_areas=[
                "Full-stack async workflow & streaming architecture",
                "PostgreSQL indexing, data modeling, and Redis caching",
                "Real-time voice agent latency & worker isolation",
                "Idempotency, retries, and failure recovery under load",
            ],
        ),
    ),
    "backend_swe": DemoPresetDefinition(
        preset_id="backend_swe",
        label="Backend Software Engineer",
        role_title="Backend Software Engineer",
        company_name="RazorFlow Pay",
        description=(
            "4-year Python/Go backend engineer (distributed APIs, PostgreSQL, Kafka/Redis) "
            "matched to a high-throughput fintech backend role."
        ),
        resume=ExtractedResume(
            basics=ResumeBasics(
                full_name="Meera Iyer",
                headline="Backend Systems Engineer",
                location="Hyderabad, India",
                summary=(
                    "Backend engineer with 4 years of experience building high-availability "
                    "payment APIs, distributed job queues, and PostgreSQL-backed ledgers."
                ),
                links=["github.com/meera-demo"],
            ),
            experience=[
                ResumeExperience(
                    company="SettleGrid FinTech",
                    role="Senior Backend Engineer",
                    location="Hyderabad",
                    start_date="Apr 2023",
                    end_date="Present",
                    highlights=[
                        (
                            "Led migration of a synchronous payout processor to an outbox + "
                            "Redis/Kafka worker pipeline processing 1.5M daily transactions."
                        ),
                        (
                            "Eliminated double-charge race conditions using SELECT FOR UPDATE "
                            "and PostgreSQL unique idempotency keys across 12 bank gateways."
                        ),
                        (
                            "Cut database connection pool exhaustion incidents to zero by adding "
                            "PgBouncer transaction pooling and circuit breakers."
                        ),
                    ],
                ),
                ResumeExperience(
                    company="CloudMesh Technologies",
                    role="Backend Engineer",
                    location="Hyderabad",
                    start_date="Jul 2021",
                    end_date="Mar 2023",
                    highlights=[
                        (
                            "Built multi-tenant rate limiting in Redis using sliding-window Lua "
                            "scripts sustaining 25k RPS at sub-2ms overhead."
                        ),
                        (
                            "Automated zero-downtime Alembic schema migrations using "
                            "expand/contract rollouts in CI."
                        ),
                    ],
                ),
            ],
            projects=[
                ResumeProject(
                    name="LedgerGuard — Double-Entry Reconciliation Engine",
                    role_or_context="Internal platform initiative",
                    technologies=["Python", "FastAPI", "PostgreSQL", "Redis", "Prometheus"],
                    highlights=[
                        (
                            "Detected settlement discrepancies within 60 seconds using incremental "
                            "watermark scans instead of nightly full-table diffs."
                        ),
                    ],
                )
            ],
            education=[
                ResumeEducation(
                    institution="IIIT Hyderabad",
                    degree="B.Tech in Computer Science",
                    start_date="2017",
                    end_date="2021",
                    gpa_or_score="8.9 / 10",
                )
            ],
            skills=[
                ResumeSkillGroup(category="Languages", items=["Python", "Go", "SQL"]),
                ResumeSkillGroup(
                    category="Backend & Queues",
                    items=["FastAPI", "gRPC", "Redis", "Kafka", "Celery", "ARQ"],
                ),
                ResumeSkillGroup(
                    category="Databases & Infra",
                    items=["PostgreSQL", "PgBouncer", "Docker", "Kubernetes", "OpenTelemetry"],
                ),
            ],
            achievements=[
                "Reduced p99 payment settlement latency by 61% during Diwali peak traffic.",
            ],
        ),
        job_description=ExtractedJobDescription(
            role_title="Backend Software Engineer",
            company_name="RazorFlow Pay",
            company_summary=(
                "High-growth payments infrastructure company processing real-time UPI, "
                "card, and merchant settlement APIs across India."
            ),
            location="Bengaluru / Hybrid",
            experience_level="3-6 years",
            employment_type="Full-time",
            role_summary=(
                "Design and scale fault-tolerant payment APIs, transactional PostgreSQL "
                "ledgers, and asynchronous reconciliation pipelines."
            ),
            responsibilities=[
                (
                    "Build highly available, idempotent REST/gRPC APIs handling bursty "
                    "payment traffic with strict correctness guarantees."
                ),
                (
                    "Design transactional outbox patterns, retry queues, and dead-letter "
                    "recovery for third-party banking webhooks."
                ),
                (
                    "Tune PostgreSQL query plans, lock contention, connection pooling, "
                    "and zero-downtime schema migrations."
                ),
                (
                    "Instrument services with structured logs, latency SLOs, and automated "
                    "circuit breakers."
                ),
            ],
            required_skills=[
                "Python or Go",
                "PostgreSQL internals & transactions",
                "Redis caching & rate limiting",
                "Distributed queues & idempotency",
                "API design & observability",
            ],
            preferred_skills=[
                "Payment ledgers or double-entry accounting",
                "Kafka / transactional outbox pattern",
                "PgBouncer & connection pool tuning",
            ],
            tech_stack=[
                "Python",
                "FastAPI",
                "Go",
                "PostgreSQL",
                "Redis",
                "Kafka",
                "PgBouncer",
                "Docker",
                "OpenTelemetry",
            ],
            interview_focus_areas=[
                "PostgreSQL transactions, isolation levels, and lock contention",
                "Idempotent webhook processing and transactional outbox design",
                "Redis rate limiting, cache stampede prevention, and backpressure",
                "Zero-downtime migrations and observability under burst traffic",
            ],
        ),
    ),
}


def list_demo_presets() -> list[DemoPresetDefinition]:
    """Return all available demo quick-fill presets in stable display order."""
    return list(_PRESETS.values())


def get_demo_preset(preset_id: str) -> DemoPresetDefinition | None:
    """Look up a demo preset by its identifier."""
    return _PRESETS.get(preset_id.strip())
