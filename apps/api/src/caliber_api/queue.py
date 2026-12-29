"""Resilient lazy ARQ Redis job queue wrapper for FastAPI routes."""

from __future__ import annotations

import asyncio
from typing import Annotated
from uuid import UUID, uuid4

from arq.connections import ArqRedis, RedisSettings, create_pool
from fastapi import Depends, Request
from redis.exceptions import RedisError

EXTRACT_RESUME_JOB_NAME = "extract_resume_job"
EXTRACT_JD_JOB_NAME = "extract_job_description_job"
GENERATE_PLAN_JOB_NAME = "generate_interview_plan_job"
EVALUATE_INTERVIEW_JOB_NAME = "evaluate_interview_job"
GENERATE_DEBRIEF_JOB_NAME = "generate_debrief_audio_job"


class QueueUnavailableError(RuntimeError):
    """Raised when Redis/ARQ cannot be reached to enqueue a background job."""


def build_redis_settings(
    redis_url: str,
    *,
    conn_timeout_sec: int = 2,
    conn_retries: int = 0,
) -> RedisSettings:
    """Build bounded-timeout ARQ ``RedisSettings`` from a Redis DSN."""
    redis_settings = RedisSettings.from_dsn(redis_url)
    redis_settings.conn_timeout = conn_timeout_sec
    redis_settings.conn_retries = conn_retries
    return redis_settings


class JobQueue:
    """Lazy, bounded-timeout ARQ Redis client that never blocks API startup."""

    def __init__(
        self,
        redis_url: str,
        *,
        connect_timeout_sec: float = 2.0,
        pool: ArqRedis | None = None,
    ) -> None:
        self.redis_url = redis_url
        self.connect_timeout_sec = connect_timeout_sec
        self._pool: ArqRedis | None = pool
        self._lock = asyncio.Lock()

    async def _get_pool(self) -> ArqRedis:
        if self._pool is not None:
            return self._pool

        async with self._lock:
            if self._pool is not None:
                return self._pool
            redis_settings = build_redis_settings(
                self.redis_url,
                conn_timeout_sec=max(1, int(self.connect_timeout_sec)),
                conn_retries=0,
            )
            try:
                async with asyncio.timeout(self.connect_timeout_sec):
                    self._pool = await create_pool(redis_settings)
            except (RedisError, OSError, TimeoutError) as exc:
                raise QueueUnavailableError(f"Failed to connect to Redis queue: {exc}") from exc
            return self._pool

    async def _reset_pool(self) -> None:
        async with self._lock:
            pool = self._pool
            self._pool = None
        if pool is not None:
            try:
                await pool.aclose()
            except Exception:
                pass

    async def _enqueue(self, job_name: str, *args: object, job_id: str) -> str:
        try:
            pool = await self._get_pool()
            async with asyncio.timeout(self.connect_timeout_sec):
                job = await pool.enqueue_job(job_name, *args, _job_id=job_id)
        except QueueUnavailableError:
            raise
        except (RedisError, OSError, TimeoutError) as exc:
            await self._reset_pool()
            raise QueueUnavailableError(f"Failed to enqueue job '{job_name}': {exc}") from exc

        return job.job_id if job is not None else job_id

    async def enqueue_extract_resume(self, resume_id: UUID) -> str:
        """Enqueue background Sarvam Document AI extraction for a resume PDF."""
        return await self._enqueue(
            EXTRACT_RESUME_JOB_NAME,
            str(resume_id),
            job_id=f"extract-resume:{resume_id}",
        )

    async def enqueue_extract_job_description(self, jd_id: UUID) -> str:
        """Enqueue background URL/PDF/text extraction for a job description."""
        return await self._enqueue(
            EXTRACT_JD_JOB_NAME,
            str(jd_id),
            job_id=f"extract-jd:{jd_id}",
        )

    async def enqueue_generate_interview_plan(self, interview_id: UUID) -> str:
        """Enqueue background ``sarvam-105b`` interview brief generation."""
        return await self._enqueue(
            GENERATE_PLAN_JOB_NAME,
            str(interview_id),
            job_id=f"generate-plan:{interview_id}",
        )

    async def enqueue_evaluate_interview(
        self,
        interview_id: UUID,
        *,
        unique_retry: bool = False,
    ) -> str:
        """Enqueue background ``deepseekv4.1-flash-1214`` post-interview transcript evaluation."""
        suffix = f":{uuid4().hex[:8]}" if unique_retry else ""
        return await self._enqueue(
            EVALUATE_INTERVIEW_JOB_NAME,
            str(interview_id),
            job_id=f"evaluate-interview:{interview_id}{suffix}",
        )

    async def enqueue_generate_debrief_audio(
        self,
        interview_id: UUID,
        *,
        unique_retry: bool = False,
    ) -> str:
        """Enqueue background Bulbul v4 Pro spoken coaching debrief synthesis."""
        suffix = f":{uuid4().hex[:8]}" if unique_retry else ""
        return await self._enqueue(
            GENERATE_DEBRIEF_JOB_NAME,
            str(interview_id),
            job_id=f"generate-debrief:{interview_id}{suffix}",
        )

    async def close(self) -> None:
        """Close the underlying Redis connection pool if it was initialized."""
        await self._reset_pool()


def get_job_queue(request: Request) -> JobQueue:
    """FastAPI dependency returning the app-lifespan ``JobQueue``."""
    return request.app.state.job_queue


JobQueueDep = Annotated[JobQueue, Depends(get_job_queue)]
