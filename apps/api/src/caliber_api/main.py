"""Module-level FastAPI application for Caliber AI."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from caliber_api.config import get_settings
from caliber_api.db import create_db_engine, create_session_factory
from caliber_api.errors import ErrorEnvelopeMiddleware, register_error_handlers
from caliber_api.routes import health, me


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Initialize and dispose the async SQLAlchemy engine across app lifecycle."""
    settings = get_settings()
    engine = create_db_engine(settings)
    application.state.engine = engine
    application.state.session_factory = create_session_factory(engine)
    try:
        yield
    finally:
        await engine.dispose()


settings = get_settings()

app = FastAPI(
    title="Caliber AI API",
    version="0.1.0",
    lifespan=lifespan,
)

register_error_handlers(app)
# Register ErrorEnvelopeMiddleware before CORSMiddleware so CORS sits outermost
# and still attaches Access-Control-Allow-Origin headers on 500 error responses.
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
