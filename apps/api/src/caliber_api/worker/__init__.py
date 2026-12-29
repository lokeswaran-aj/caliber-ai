"""ARQ background worker package for Caliber AI.

Run locally:
    uv run --package caliber-api arq caliber_api.worker.WorkerSettings
"""

from caliber_api.worker.common import (
    JOB_INTERNAL_DEADLINE_SECONDS,
    JOB_MAX_TRIES,
    JOB_TIMEOUT_SECONDS,
    STALE_JOB_ERROR_MESSAGE,
    STALE_JOB_TIMEOUT_MINUTES,
)
from caliber_api.worker.debrief_jobs import generate_debrief_audio_job
from caliber_api.worker.jd_jobs import extract_job_description_job
from caliber_api.worker.plan_jobs import generate_interview_plan_job
from caliber_api.worker.reaper import reap_stale_jobs
from caliber_api.worker.report_jobs import evaluate_interview_job
from caliber_api.worker.resume_jobs import extract_resume_job
from caliber_api.worker.settings import WorkerSettings, on_shutdown, on_startup

__all__ = [
    "JOB_INTERNAL_DEADLINE_SECONDS",
    "JOB_MAX_TRIES",
    "JOB_TIMEOUT_SECONDS",
    "STALE_JOB_ERROR_MESSAGE",
    "STALE_JOB_TIMEOUT_MINUTES",
    "WorkerSettings",
    "evaluate_interview_job",
    "extract_job_description_job",
    "extract_resume_job",
    "generate_debrief_audio_job",
    "generate_interview_plan_job",
    "on_shutdown",
    "on_startup",
    "reap_stale_jobs",
]
