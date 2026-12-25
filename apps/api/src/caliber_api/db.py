"""Async SQLAlchemy engine, session dependency, and declarative base."""

from __future__ import annotations

from collections.abc import AsyncIterator, MutableMapping
from typing import Annotated, Any

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.schema import SchemaItem

from caliber_api.config import ApiSettings

BETTER_AUTH_TABLES: frozenset[str] = frozenset(
    {"user", "session", "account", "verification", "jwks"}
)


class Base(DeclarativeBase):
    """Declarative base for Caliber AI application tables (added in Module 3+)."""


def alembic_include_name(
    name: str | None,
    type_: str,
    parent_names: MutableMapping[str, str | None],
) -> bool:
    """Exclude Better Auth-owned database tables during Alembic reflection."""
    if type_ == "table":
        return name not in BETTER_AUTH_TABLES
    parent_table = parent_names.get("table_name")
    if parent_table in BETTER_AUTH_TABLES:
        return False
    return True


def alembic_include_object(
    obj: SchemaItem,
    name: str | None,
    type_: str,
    reflected: bool,
    compare_to: SchemaItem | None,
) -> bool:
    """Exclude Better Auth tables (both reflected and metadata FK stubs) from autogenerate."""
    del reflected, compare_to
    if type_ == "table":
        return name not in BETTER_AUTH_TABLES
    owner_table: Any = getattr(obj, "table", None)
    if owner_table is not None and getattr(owner_table, "name", None) in BETTER_AUTH_TABLES:
        return False
    return True


def create_db_engine(settings: ApiSettings) -> AsyncEngine:
    """Create the async SQLAlchemy engine using psycopg3 with a bounded connect timeout."""
    url = settings.sqlalchemy_database_url
    connect_args: dict[str, object] = {}
    if url.startswith("postgresql"):
        connect_args["connect_timeout"] = settings.db_connect_timeout_sec
    return create_async_engine(
        url,
        pool_pre_ping=True,
        connect_args=connect_args,
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Create the async session factory bound to the app engine."""
    return async_sessionmaker(bind=engine, expire_on_commit=False)


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Yield a request-scoped async SQLAlchemy session from app lifespan state."""
    session_factory: async_sessionmaker[AsyncSession] = request.app.state.session_factory
    async with session_factory() as session:
        yield session


DbSessionDep = Annotated[AsyncSession, Depends(get_db_session)]
