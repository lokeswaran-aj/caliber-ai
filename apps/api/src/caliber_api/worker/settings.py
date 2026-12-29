"""ARQ worker lifecycle hooks and WorkerSettings entrypoint."""

from __future__ import annotations

import logging
from typing import Any

from arq import cron
from firecrawl import AsyncFirecrawl
from sarvamai import AsyncSarvamAI
from sqlalchemy.ext.asyncio import AsyncEngine

from caliber_api.config import get_settings
from caliber_api.db import create_db_engine, create_session_factory
from caliber_api.queue import build_redis_settings
from caliber_api.services import DebriefSynthesizer, FirecrawlScraper, SarvamExtractor
from caliber_api.worker.common import JOB_MAX_TRIES, JOB_TIMEOUT_SECONDS
from caliber_api.worker.debrief_jobs import generate_debrief_audio_job
from caliber_api.worker.jd_jobs import extract_job_description_job
from caliber_api.worker.plan_jobs import generate_interview_plan_job
from caliber_api.worker.reaper import reap_stale_jobs
from caliber_api.worker.report_jobs import evaluate_interview_job
from caliber_api.worker.resume_jobs import extract_resume_job
from caliber_shared.storage import ObjectStorage, StorageError

logger = logging.getLogger("caliber_api.worker")


def _configure_worker_logging() -> None:
    """Ensure caliber_api worker INFO logs are emitted under ARQ's default log config."""
    pkg_logger = logging.getLogger("caliber_api")
    if pkg_logger.level == logging.NOTSET:
        pkg_logger.setLevel(logging.INFO)
    if not pkg_logger.handlers and not logging.getLogger().handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        pkg_logger.addHandler(handler)


async def on_startup(ctx: dict[str, Any]) -> None:
    """Initialize DB, ObjectStorage, SarvamExtractor, and FirecrawlScraper for the worker."""
    _configure_worker_logging()
    settings = get_settings()
    if not settings.sarvam_api_key:
        logger.warning(
            "SARVAM_API_KEY is not configured; PDF/text extraction and interview planning "
            "jobs will fail until it is set."
        )
    if not settings.firecrawl_api_key:
        logger.warning(
            "FIRECRAWL_API_KEY is not configured; job URL scraping jobs will fail until it is set."
        )

    engine = create_db_engine(settings)
    storage = ObjectStorage(
        settings.gcs_bucket_name,
        api_endpoint=settings.storage_emulator_host,
        timeout_sec=10.0,
    )
    if settings.storage_emulator_host:
        try:
            await storage.ensure_bucket()
        except StorageError:
            logger.warning("Worker could not reach object storage on startup; will retry per job.")

    sarvam_client = AsyncSarvamAI(
        api_subscription_key=settings.sarvam_api_key or "",
        timeout=120.0,
    )
    firecrawl_client = AsyncFirecrawl(api_key=settings.firecrawl_api_key or "")

    ctx["engine"] = engine
    ctx["session_factory"] = create_session_factory(engine)
    ctx["storage"] = storage
    ctx["sarvam_extractor"] = SarvamExtractor(sarvam_client)
    ctx["debrief_synthesizer"] = DebriefSynthesizer(
        api_key=settings.sarvam_api_key or "",
        model=settings.sarvam_debrief_model,
        speaker=settings.sarvam_debrief_speaker,
    )
    ctx["firecrawl_scraper"] = FirecrawlScraper(firecrawl_client)
    ctx["max_tries"] = JOB_MAX_TRIES


async def on_shutdown(ctx: dict[str, Any]) -> None:
    """Dispose worker DB engine cleanly on shutdown."""
    engine: AsyncEngine | None = ctx.get("engine")
    if engine is not None:
        await engine.dispose()


class WorkerSettings:
    """ARQ worker entrypoint settings."""

    functions = [
        extract_resume_job,
        extract_job_description_job,
        generate_interview_plan_job,
        evaluate_interview_job,
        generate_debrief_audio_job,
    ]
    cron_jobs = [
        cron(
            reap_stale_jobs,
            minute={0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55},
        )
    ]
    on_startup = on_startup
    on_shutdown = on_shutdown
    redis_settings = build_redis_settings(
        get_settings().redis_url,
        conn_timeout_sec=5,
        conn_retries=5,
    )
    job_timeout = JOB_TIMEOUT_SECONDS
    max_tries = JOB_MAX_TRIES
    keep_result = 0
