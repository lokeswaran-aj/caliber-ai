"""Module-level FastAPI application for Caliber AI."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from caliber_api.config import get_settings
from caliber_api.db import create_db_engine, create_session_factory
from caliber_api.errors import (
    ErrorEnvelopeMiddleware,
    MaxBodySizeMiddleware,
    register_error_handlers,
)
from caliber_api.queue import JobQueue
from caliber_api.routes import (
    demo,
    health,
    internal_interviews,
    interviews,
    job_descriptions,
    me,
    memories,
    resumes,
)
from caliber_api.services.livekit_service import LiveKitService
from caliber_shared.storage import ObjectStorage, StorageError

logger = logging.getLogger("caliber_api")
settings = get_settings()

# Slightly above the 10 MiB PDF limit to allow multipart/form-data framing overhead.
MAX_REQUEST_BODY_BYTES = 11 * 1024 * 1024


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Initialize and dispose DB engine, ObjectStorage, and lazy JobQueue cleanly."""
    engine = create_db_engine(settings)
    storage = ObjectStorage(
        settings.gcs_bucket_name,
        api_endpoint=settings.storage_emulator_host,
        timeout_sec=15.0,
    )
    job_queue = JobQueue(settings.redis_url, connect_timeout_sec=2.0)

    application.state.session_factory = create_session_factory(engine)
    application.state.storage = storage
    application.state.job_queue = job_queue
    application.state.livekit_service = LiveKitService(settings)

    # Best-effort bucket check on boot; never crash startup if storage is temporarily offline.
    if settings.storage_emulator_host:
        try:
            await storage.ensure_bucket()
        except StorageError:
            logger.warning(
                "Object storage emulator not reachable at startup; continuing in degraded mode."
            )

    try:
        yield
    finally:
        await job_queue.close()
        await engine.dispose()


app = FastAPI(
    title="Caliber AI API",
    version="0.1.0",
    lifespan=lifespan,
)

register_error_handlers(app)
# Register MaxBodySizeMiddleware and ErrorEnvelopeMiddleware before CORSMiddleware so CORS
# sits outermost and still attaches Access-Control-Allow-Origin headers on 413/500 responses.
app.add_middleware(MaxBodySizeMiddleware, max_body_bytes=MAX_REQUEST_BODY_BYTES)
app.add_middleware(ErrorEnvelopeMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.api_cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

app.include_router(health.router)
app.include_router(me.router)
app.include_router(resumes.router)
app.include_router(job_descriptions.router)
app.include_router(demo.router)
app.include_router(interviews.router)
app.include_router(memories.router)
app.include_router(internal_interviews.router)
