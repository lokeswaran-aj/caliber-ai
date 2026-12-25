"""Common SQLAlchemy model helpers and Better Auth metadata FK stub."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Column, Table, Text

from caliber_api.db import Base


def utcnow() -> datetime:
    """Return a timezone-aware UTC timestamp for Python-side default/onupdate columns."""
    return datetime.now(UTC)


# Lightweight metadata stub for Better Auth's ``user`` table so SQLAlchemy can resolve
# ForeignKey("user.id"). Excluded from Alembic autogenerate by BETTER_AUTH_TABLES guards.
better_auth_user_table = Table(
    "user",
    Base.metadata,
    Column("id", Text, primary_key=True),
)
