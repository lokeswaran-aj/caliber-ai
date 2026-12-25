"""Health check route verifying live PostgreSQL connectivity."""

from __future__ import annotations

import logging
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from caliber_api.db import DbSessionDep
from caliber_api.errors import APIError

logger = logging.getLogger("caliber_api")

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    database: Literal["ok"] = "ok"


@router.get("/health")
async def health_check(db: DbSessionDep) -> HealthResponse:
    """Confirm the API process and PostgreSQL connection are healthy."""
    try:
        await db.execute(text("SELECT 1"))
    except (SQLAlchemyError, OSError, TimeoutError) as exc:
        logger.warning("Database health check failed: %s", exc)
        raise APIError(
            status_code=503,
            code="SERVICE_UNAVAILABLE",
            message="Database is unavailable.",
        ) from exc
    return HealthResponse()
