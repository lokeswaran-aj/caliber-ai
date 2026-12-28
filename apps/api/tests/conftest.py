"""Shared pytest fixtures for Caliber AI API tests (unit doubles + real Postgres harness)."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
from sqlalchemy import create_engine, insert, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

import caliber_api.models  # noqa: F401
from caliber_api.config import get_settings
from caliber_api.db import Base
from caliber_api.models import better_auth_user_table


class FakeDbSession:
    """Minimal async DB session double for unit testing health and error paths."""

    def __init__(self, *, error: Exception | None = None) -> None:
        self._error = error

    async def execute(self, statement: Any) -> Any:
        if self._error is not None:
            raise self._error
        return 1


def _resolve_test_database_url() -> str:
    override = os.getenv("TEST_DATABASE_URL")
    if override:
        if override.startswith("postgresql://"):
            return override.replace("postgresql://", "postgresql+psycopg://", 1)
        return override

    base_url = make_url(get_settings().sqlalchemy_database_url)
    test_db_name = f"{base_url.database}_test"
    return base_url.set(database=test_db_name).render_as_string(hide_password=False)


def _ensure_test_database(test_url_str: str) -> None:
    test_url = make_url(test_url_str)
    db_name = test_url.database
    if not db_name or not db_name.replace("_", "").isalnum():
        raise ValueError(f"Unsafe test database name: {db_name!r}")

    admin_url = test_url.set(database="postgres")
    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    try:
        with admin_engine.connect() as conn:
            exists = conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": db_name},
            ).scalar()
            if not exists:
                conn.execute(text(f'CREATE DATABASE "{db_name}"'))
    finally:
        admin_engine.dispose()


@pytest.fixture(scope="session")
def pg_test_database_url() -> str:
    """Ensure an isolated PostgreSQL test database exists with fresh schema once per session."""
    test_url = _resolve_test_database_url()
    _ensure_test_database(test_url)

    sync_engine = create_engine(test_url, poolclass=NullPool)
    try:
        Base.metadata.drop_all(sync_engine)
        Base.metadata.create_all(sync_engine)
    finally:
        sync_engine.dispose()

    return test_url


@pytest.fixture
async def pg_engine(pg_test_database_url: str) -> AsyncIterator[AsyncEngine]:
    """Function-scoped async engine bound to the current test event loop."""
    engine = create_async_engine(pg_test_database_url, poolclass=NullPool)
    try:
        yield engine
    finally:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "TRUNCATE TABLE user_memories, interviews, resumes, "
                    'job_descriptions, "user" CASCADE'
                )
            )
        await engine.dispose()


@pytest.fixture
async def pg_session_factory(
    pg_engine: AsyncEngine,
) -> async_sessionmaker[AsyncSession]:
    """Return an async_sessionmaker connected to the isolated test Postgres database."""
    return async_sessionmaker(bind=pg_engine, expire_on_commit=False)


@pytest.fixture
async def pg_session(
    pg_session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    """Yield an AsyncSession for a single real-Postgres test."""
    async with pg_session_factory() as session:
        yield session


async def seed_test_user(session: AsyncSession, user_id: str = "user-test-1") -> str:
    """Insert a stub Better Auth user row and flush so FK constraints succeed."""
    await session.execute(insert(better_auth_user_table).values(id=user_id))
    await session.flush()
    return user_id


@pytest.fixture
async def api_client() -> AsyncIterator[httpx.AsyncClient]:
    """Return an AsyncClient bound to the FastAPI app with dependency overrides cleared after."""
    from caliber_api.main import app

    try:
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client
    finally:
        app.dependency_overrides.clear()
