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
    source_url: str
    raw_text: str
    resume: ExtractedResume
    job_description: ExtractedJobDescription


_MODEL_API_PLATFORM_JD_TEXT = """\
About Sarvam

Sarvam is building the bedrock of Sovereign AI for India. The company is developing India's \
full-stack sovereign AI platform, building across research, models, infrastructure and \
applications with a singular focus on making AI genuinely work for India. Sarvam works with \
leading enterprises and public institutions and is backed by Lightspeed, Peak XV and Khosla \
Ventures. Sarvam partners with India's leading brands, including Tata Capital, SBI Life, CRED, \
IDFC and LIC.

About the role

Sarvam's model APIs (ASR, TTS, Vision, LLM, Translate) are how developers and enterprises ship \
products on our foundation models. The platform handles tens of millions of API calls every day, \
over HTTP and WebSockets, with metering, billing, prepaid wallets and rate-limiting all part of \
the same stack.

We are hiring a Software Engineer to own major parts of this platform end to end, working closely \
with the Staff Engineer who leads its architecture. You will take an area such as speech to text \
pipeline, or text to speech pipeline, and be accountable for its reliability, performance and \
end-to-end latencies. This role is for someone who is obsessed with latencies, optimizes services \
and network paths to shave off milliseconds, ships fast, reasons from first principles, and treats \
AI as the default way to get engineering work done.

What you will do

Own a platform area end to end
• Own one or more major parts of the platform, such as the WebSocket streaming layer, a speech \
recognition pipeline, or text to speech pipeline: build, operate and improve them.
• Turn loosely defined goals into RFCs, milestones and shipped results, and write down the \
decisions and trade-offs.
• Be accountable after launch: on-call, incident response, root-cause analysis and follow-through \
on fixes.
• Make the call when a decision is needed, and own the outcome.
• Obsessed with latencies, dissecting existing services to understand the system, and tuning the \
right knobs to optimize performance.
• Bring services across without regressions in customer-facing APIs, latency or reliability.

Build real-time and model-serving pipelines
• Build and operate streaming infrastructure: WebSocket connections, long-lived sessions, \
queue-based batch processing, backpressure and low-latency model invocation.
• Engineer audio pipelines: TTS chunking around model context limits, sample-rate conversion and \
format encoding, and VAD-based silence detection for ASR.
• Hold your services to sub-100ms latency SLOs in a multi-tenant environment, and know where \
every millisecond goes.

Think in systems and from first principles
• Reasons from constraints: latency budgets per hop, throughput, cost per request, failure modes \
and tenant isolation.
• Use back-of-the-envelope estimates to decide what to build, what to optimize and what to leave \
alone.
• Prefer simple designs you can fully explain over clever ones you cannot.
• Build in observability from day one: logging, metrics and tracing that let anyone debug \
production quickly.

Raise the bar for the team
• Strengthen the integration testing harness so the team can ship fast without breaking \
customer-facing APIs.
• Partner with the Inference and MLOps teams on making model serving fast, reliable and operable.
• Mentor junior engineers through RFC reviews, code review and pairing.
• Practice design-first, documentation-first engineering: RFCs before code, no tribal knowledge.

What we are looking for
• 4–6 years of building and operating production backend systems.
• At least one service you owned end to end under real load, including what broke and what you \
changed.
• Strong distributed-systems fundamentals: concurrency, networking, queues, caching, consistency \
and failure modes.
• Experience with low-latency or high-throughput services, and comfort reasoning about p95 and \
p99 latency.
• Solid fundamentals with a relational database and a cache, such as PostgreSQL and Redis: schema \
design, query performance and caching strategy.
• Fluency in at least one backend language and willingness to work in both Python and Golang.
• Experience running services with containers, CI/CD and production monitoring.
• Daily, hands-on use of AI tools in your engineering workflow, with concrete examples of what \
you automated or sped up.
• A bias for action: fast on reversible decisions, careful on irreversible ones.
• Clear writing, especially RFCs and design docs that others can act on.

Good to have (not required)
• Voice AI or real-time audio experience: WebSockets, WebRTC, streaming ASR or TTS, or audio \
processing with FFmpeg or pyav, codecs, sample rates and VAD.
• Production experience in Go, or in Python with FastAPI.
• Experience serving LLM, ASR, TTS or vision models in production.
• Experience building metering, billing, wallet or payments infrastructure.
• Running services on Kubernetes in production.
• Time at an early- or growth-stage startup.
"""

_MLOPS_ENGINEER_JD_TEXT = """\
About Sarvam

Sarvam is building the bedrock of Sovereign AI for India. The company is developing India's \
full-stack sovereign AI platform, building across research, models, infrastructure and \
applications with a singular focus on making AI genuinely work for India. Sarvam works with \
leading enterprises and public institutions and is backed by Lightspeed, Peak XV, and Khosla \
Ventures. Sarvam partners with India's leading brands, including Tata Capital, SBI Life, CRED, \
IDFC, and LIC.

About the Role

The MLOps Engineer owns the model lifecycle across all defence and strategic sector deployments — \
from serving infrastructure and monitoring to evaluation pipelines and environment management. \
You ensure the system is always on, always accurate, and always auditable.

You will work across both layers: supporting Strategic Deployment Engineers in the field, and \
owning the model deployment infrastructure for new products being built by the product \
engineering team. The standards here are uncompromising — a model failure is not a UX problem, \
it is an operational risk.

What You'll Do
• Design and operate model serving infrastructure across on-prem and cloud deployments
• Build and maintain CI/CD pipelines for model updates, rollbacks, and evaluation-gated \
deployments
• Monitor model performance in production — latency, accuracy drift, throughput, failure modes — \
and build systems that surface issues before clients do
• Build evaluation infrastructure: harnesses, A/B testing, and model comparison tooling for field \
and lab use
• Manage containerised model serving in constrained, air-gapped, and edge environments
• Collaborate with Data Scientists on eval pipelines; own the infrastructure layer underneath
• Create runbooks and operational playbooks that Strategic Deployment Engineers can use in the \
field
• Own incident response for model-layer failures across all active deployments

What We're Looking For
• 3–5 years in ML engineering or MLOps with at least one production LLM or ML system in \
continuous operation
• Deep expertise in model serving: vLLM, TGI, Triton Inference Server, or equivalent; experience \
with quantised model formats (GGUF, AWQ, GPTQ)
• Experience fine-tuning and adapting models in constrained, on-prem, or air-gapped environments, \
including managing data pipelines and compute limitations specific to the environment
• Containerisation experience with Docker, Kubernetes, or lightweight alternatives (K3s, K0s) \
for constrained and edge environments; familiarity with deploying across heterogeneous hardware \
and infrastructure configurations
• Monitoring and observability using Prometheus, Grafana, or equivalent; ability to build custom \
eval dashboards
• Python fluency; familiarity with fine-tuning workflows and model evaluation frameworks
• Hands-on experience with CI/CD tooling for ML pipelines: GitHub Actions, ArgoCD, DVC, or similar
"""


_PRESETS: dict[str, DemoPresetDefinition] = {
    "fullstack_ai": DemoPresetDefinition(
        preset_id="fullstack_ai",
        label="AI Engineer (Model API Platform)",
        role_title="Software Development Engineer 2, Model API Platform",
        company_name="Sarvam AI",
        description=(
            "Exact Sarvam AI Model API Platform posting (ASR, TTS, Vision, LLM, Translate "
            "streaming pipelines, sub-100ms SLOs, Python/FastAPI & Go, PostgreSQL, Redis)."
        ),
        source_url="https://jobs.ashbyhq.com/sarvam/0371342b-5cb8-487b-9310-4d0eb5b37f47",
        raw_text=_MODEL_API_PLATFORM_JD_TEXT,
        resume=ExtractedResume(
            basics=ResumeBasics(
                full_name="Aarav Sharma",
                headline="AI & Real-Time Systems Engineer",
                location="Bengaluru, India",
                summary=(
                    "AI systems engineer with 4+ years of experience building low-latency "
                    "Python/FastAPI, Go, PostgreSQL, Redis, WebSocket/WebRTC audio pipelines, "
                    "and streaming ASR/LLM/TTS services."
                ),
                links=["github.com/aarav-demo"],
            ),
            experience=[
                ResumeExperience(
                    company="VaniFlow Labs",
                    role="Software Engineer II (Voice & AI Platform)",
                    location="Bengaluru",
                    start_date="Jul 2023",
                    end_date="Present",
                    highlights=[
                        (
                            "Built a real-time streaming voice platform over WebSockets and "
                            "LiveKit handling 2,500+ concurrent ASR/LLM/TTS sessions with PyAV "
                            "resampling and VAD-based silence detection."
                        ),
                        (
                            "Decoupled post-call metering, transcript persistence, and LLM "
                            "evaluation into idempotent Redis/ARQ workers, cutting p95 API "
                            "latency from 1.8s to 92ms."
                        ),
                        (
                            "Implemented multi-tenant Redis sliding-window rate limiting and "
                            "prepaid usage metering backed by PostgreSQL transactional ledgers."
                        ),
                    ],
                ),
                ResumeExperience(
                    company="KiteStack Systems",
                    role="Software Engineer",
                    location="Bengaluru",
                    start_date="Jun 2021",
                    end_date="Jun 2023",
                    highlights=[
                        (
                            "Designed PostgreSQL composite indexes and keyset pagination for a "
                            "12M-row API telemetry table, reducing p99 query time by 78%."
                        ),
                        (
                            "Implemented webhook and billing ingestion with PostgreSQL UNIQUE "
                            "idempotency constraints and dead-letter retry workflows."
                        ),
                    ],
                ),
            ],
            projects=[
                ResumeProject(
                    name="EvalPulse — Voice & Inference Latency Profiler",
                    role_or_context="Open-source side project",
                    technologies=["Python", "FastAPI", "Go", "PostgreSQL", "Redis", "PyAV"],
                    highlights=[
                        (
                            "Built a per-hop latency waterfall capturing WebSocket ingress, "
                            "VAD chunking, STT finalization, LLM TTFT, and TTS first-byte times."
                        ),
                    ],
                )
            ],
            education=[
                ResumeEducation(
                    institution="NIT Surathkal",
                    degree="B.Tech in Computer Science and Engineering",
                    start_date="2017",
                    end_date="2021",
                    gpa_or_score="8.7 / 10",
                )
            ],
            skills=[
                ResumeSkillGroup(
                    category="Languages",
                    items=["Python", "Go", "TypeScript", "SQL"],
                ),
                ResumeSkillGroup(
                    category="Backend & Data",
                    items=["FastAPI", "PostgreSQL", "SQLAlchemy", "Redis", "ARQ", "Docker"],
                ),
                ResumeSkillGroup(
                    category="AI & Real-Time Audio",
                    items=[
                        "WebSockets",
                        "WebRTC",
                        "LiveKit",
                        "Streaming ASR/TTS",
                        "PyAV",
                        "FFmpeg",
                        "VAD",
                    ],
                ),
                ResumeSkillGroup(
                    category="Infra & Observability",
                    items=["Kubernetes", "OpenTelemetry", "Prometheus", "CI/CD"],
                ),
            ],
            achievements=[
                "Winner, Bengaluru GenAI Systems Hackathon 2024 (Real-Time Voice Track).",
            ],
        ),
        job_description=ExtractedJobDescription(
            role_title="Software Development Engineer 2, Model API Platform",
            company_name="Sarvam AI",
            company_summary=(
                "Sarvam is building the bedrock of Sovereign AI for India — developing India's "
                "full-stack sovereign AI platform across research, models, infrastructure and "
                "applications for leading enterprises and public institutions."
            ),
            location="Bengaluru",
            experience_level="4-6 years",
            employment_type="Full-time",
            role_summary=(
                "Own major parts of Sarvam's model APIs platform (ASR, TTS, Vision, LLM, "
                "Translate) handling tens of millions of daily HTTP and WebSocket API calls with "
                "metering, billing, prepaid wallets, rate-limiting, and sub-100ms latency SLOs."
            ),
            responsibilities=[
                (
                    "Own one or more major parts of the platform, such as the WebSocket streaming "
                    "layer, a speech recognition pipeline, or text to speech pipeline: build, "
                    "operate and improve them."
                ),
                (
                    "Build and operate streaming infrastructure: WebSocket connections, "
                    "long-lived sessions, queue-based batch processing, backpressure and "
                    "low-latency model invocation."
                ),
                (
                    "Engineer audio pipelines: TTS chunking around model context limits, "
                    "sample-rate conversion and format encoding, and VAD-based silence detection "
                    "for ASR."
                ),
                (
                    "Hold services to sub-100ms latency SLOs in a multi-tenant environment, "
                    "reasoning from latency budgets per hop, throughput, cost per request, "
                    "failure modes, and tenant isolation."
                ),
                (
                    "Turn loosely defined goals into RFCs, milestones and shipped results; own "
                    "post-launch on-call, incident response, observability, and integration "
                    "testing harnesses."
                ),
            ],
            required_skills=[
                "4-6 years building and operating production backend systems",
                "Distributed systems: concurrency, networking, queues, caching, consistency",
                "Low-latency / high-throughput services and p95/p99 latency reasoning",
                "PostgreSQL & Redis (schema design, query performance, caching strategy)",
                "Python and Golang",
                "Containers, CI/CD, and production monitoring",
            ],
            preferred_skills=[
                (
                    "Voice AI / real-time audio: WebSockets, WebRTC, streaming ASR/TTS, "
                    "FFmpeg/PyAV, VAD"
                ),
                "Production Python with FastAPI or Go",
                "Serving LLM, ASR, TTS, or Vision models in production",
                "Metering, billing, prepaid wallets, or payments infrastructure",
                "Running services on Kubernetes in production",
            ],
            tech_stack=[
                "Python",
                "FastAPI",
                "Golang",
                "PostgreSQL",
                "Redis",
                "WebSockets",
                "WebRTC",
                "FFmpeg",
                "PyAV",
                "Kubernetes",
                "Docker",
            ],
            interview_focus_areas=[
                "WebSocket streaming, backpressure, and sub-100ms multi-tenant latency SLOs",
                "Real-time ASR/TTS audio pipelines (TTS chunking, resampling, codecs, VAD)",
                "PostgreSQL & Redis design for metering, prepaid wallets, and rate limiting",
                "First-principles capacity estimation, failure modes, and RFC-driven ownership",
            ],
        ),
    ),
    "backend_swe": DemoPresetDefinition(
        preset_id="backend_swe",
        label="ML Engineer (MLOps)",
        role_title="Machine Learning Operations Engineer",
        company_name="Sarvam AI",
        description=(
            "Exact Sarvam AI Machine Learning Operations Engineer posting (vLLM/TGI/Triton "
            "serving, GGUF/AWQ/GPTQ quantisation, constrained/on-prem fine-tuning, eval harnesses)."
        ),
        source_url="https://jobs.ashbyhq.com/sarvam/e7f783e8-6378-4158-97d5-48a397a91698",
        raw_text=_MLOPS_ENGINEER_JD_TEXT,
        resume=ExtractedResume(
            basics=ResumeBasics(
                full_name="Meera Iyer",
                headline="ML & MLOps Engineer",
                location="Bengaluru / Delhi, India",
                summary=(
                    "MLOps and ML systems engineer with 4 years of experience operating production "
                    "LLM serving stacks (vLLM, Triton, TGI), model quantisation, evaluation-gated "
                    "CI/CD, and air-gapped Kubernetes deployments."
                ),
                links=["github.com/meera-demo"],
            ),
            experience=[
                ResumeExperience(
                    company="TensorForge AI",
                    role="Senior ML Infrastructure / MLOps Engineer",
                    location="Bengaluru",
                    start_date="Apr 2023",
                    end_date="Present",
                    highlights=[
                        (
                            "Designed and operated multi-model LLM serving clusters on vLLM and "
                            "Triton Inference Server across cloud and on-prem enterprise GPUs, "
                            "cutting p95 time-to-first-token by 47%."
                        ),
                        (
                            "Quantised 70B and 8B domain-adapted models to AWQ and GGUF formats "
                            "for constrained edge/on-prem hardware with <1.2% accuracy regression "
                            "verified via automated eval harnesses."
                        ),
                        (
                            "Built evaluation-gated model release pipelines using GitHub Actions, "
                            "ArgoCD, and DVC with automated canary rollbacks on latency or drift."
                        ),
                    ],
                ),
                ResumeExperience(
                    company="CloudMesh Technologies",
                    role="Machine Learning Engineer",
                    location="Hyderabad",
                    start_date="Jul 2021",
                    end_date="Mar 2023",
                    highlights=[
                        (
                            "Built LoRA/QLoRA fine-tuning and dataset curation pipelines in "
                            "PyTorch for constrained compute clusters with reproducible "
                            "DVC lineage."
                        ),
                        (
                            "Instrumented model serving health, GPU utilization, token throughput, "
                            "and accuracy drift dashboards in Prometheus and Grafana."
                        ),
                    ],
                ),
            ],
            projects=[
                ResumeProject(
                    name="EvalGate — Automated LLM Release & Drift Harness",
                    role_or_context="Internal platform initiative",
                    technologies=["Python", "vLLM", "Kubernetes", "Prometheus", "Grafana", "DVC"],
                    highlights=[
                        (
                            "Implemented side-by-side A/B model comparison and regression gates "
                            "that block quantized checkpoint promotions when accuracy drops."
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
                ResumeSkillGroup(category="Languages & ML", items=["Python", "PyTorch", "SQL"]),
                ResumeSkillGroup(
                    category="Model Serving & Quantisation",
                    items=["vLLM", "Triton Inference Server", "TGI", "AWQ", "GPTQ", "GGUF"],
                ),
                ResumeSkillGroup(
                    category="MLOps, Infra & Observability",
                    items=[
                        "Docker",
                        "Kubernetes",
                        "K3s",
                        "ArgoCD",
                        "GitHub Actions",
                        "DVC",
                        "Prometheus",
                        "Grafana",
                    ],
                ),
            ],
            achievements=[
                (
                    "Maintained 99.95% serving availability across 6 on-prem enterprise "
                    "LLM deployments."
                ),
            ],
        ),
        job_description=ExtractedJobDescription(
            role_title="Machine Learning Operations Engineer",
            company_name="Sarvam AI",
            company_summary=(
                "Sarvam is building the bedrock of Sovereign AI for India — developing India's "
                "full-stack sovereign AI platform across research, models, infrastructure and "
                "applications for leading enterprises and public institutions."
            ),
            location="Delhi",
            experience_level="3-5 years",
            employment_type="Full-time",
            role_summary=(
                "Own the model lifecycle across defence and strategic sector deployments — from "
                "on-prem/cloud model serving infrastructure and monitoring to evaluation-gated "
                "CI/CD pipelines and air-gapped environment management."
            ),
            responsibilities=[
                (
                    "Design and operate model serving infrastructure across on-prem and "
                    "cloud deployments"
                ),
                (
                    "Build and maintain CI/CD pipelines for model updates, rollbacks, and "
                    "evaluation-gated deployments"
                ),
                (
                    "Monitor model performance in production — latency, accuracy drift, "
                    "throughput, failure modes — and surface issues before clients do"
                ),
                (
                    "Build evaluation infrastructure: harnesses, A/B testing, and model "
                    "comparison tooling for field and lab use"
                ),
                (
                    "Manage containerised model serving in constrained, air-gapped, and edge "
                    "environments; create operational runbooks and own model-layer incident "
                    "response"
                ),
            ],
            required_skills=[
                "3-5 years in ML engineering or MLOps with a production LLM/ML system",
                "Model serving: vLLM, TGI, Triton Inference Server",
                "Quantised model formats: GGUF, AWQ, GPTQ",
                (
                    "Fine-tuning and adapting models in constrained, on-prem, or "
                    "air-gapped environments"
                ),
                "Docker, Kubernetes, or lightweight alternatives (K3s, K0s)",
                "Monitoring & observability: Prometheus, Grafana, custom eval dashboards",
                "Python fluency and ML CI/CD tooling (GitHub Actions, ArgoCD, DVC)",
            ],
            preferred_skills=[
                "Deploying across heterogeneous hardware and edge infrastructure",
                "Evaluation harnesses, A/B testing, and model comparison tooling",
                "Operational runbooks and model-layer incident response",
            ],
            tech_stack=[
                "Python",
                "vLLM",
                "TGI",
                "Triton Inference Server",
                "GGUF",
                "AWQ",
                "GPTQ",
                "Docker",
                "Kubernetes",
                "K3s",
                "Prometheus",
                "Grafana",
                "GitHub Actions",
                "ArgoCD",
                "DVC",
            ],
            interview_focus_areas=[
                (
                    "LLM serving internals & throughput/latency tuning "
                    "(vLLM, Triton, KV cache, batching)"
                ),
                (
                    "Model quantisation trade-offs (AWQ, GPTQ, GGUF) and "
                    "constrained/air-gapped fine-tuning"
                ),
                "Evaluation-gated ML CI/CD, safe rollbacks, and A/B model comparison harnesses",
                (
                    "Production ML observability (latency, accuracy drift, failure modes) "
                    "and incident response"
                ),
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
