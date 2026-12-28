"""Tests for Alembic Better Auth table exclusion filters in caliber_api.db."""

from __future__ import annotations

import pytest
from sqlalchemy import Column, ForeignKey, MetaData, String, Table

from caliber_api.db import (
    BETTER_AUTH_TABLES,
    alembic_include_name,
    alembic_include_object,
)


@pytest.mark.parametrize("table_name", sorted(BETTER_AUTH_TABLES))
def test_include_name_excludes_better_auth_tables(table_name: str) -> None:
    assert alembic_include_name(table_name, "table", {}) is False


@pytest.mark.parametrize(
    "table_name", ["resumes", "interviews", "transcript_turns", "user_memories"]
)
def test_include_name_allows_app_tables(table_name: str) -> None:
    assert alembic_include_name(table_name, "table", {}) is True


@pytest.mark.parametrize("reflected", [True, False])
@pytest.mark.parametrize("table_name", sorted(BETTER_AUTH_TABLES))
def test_include_object_excludes_better_auth_tables_whether_reflected_or_stub(
    table_name: str,
    reflected: bool,
) -> None:
    metadata = MetaData()
    table = Table(table_name, metadata, Column("id", String, primary_key=True))

    assert alembic_include_object(table, table_name, "table", reflected, None) is False


def test_include_object_allows_app_table_and_fk_referencing_better_auth_user() -> None:
    metadata = MetaData()
    user_stub = Table("user", metadata, Column("id", String, primary_key=True))
    resumes = Table(
        "resumes",
        metadata,
        Column("id", String, primary_key=True),
        Column("user_id", String, ForeignKey("user.id"), nullable=False),
    )
    fk = next(iter(resumes.foreign_key_constraints))

    assert alembic_include_object(user_stub, "user", "table", False, None) is False
    assert alembic_include_object(resumes, "resumes", "table", False, None) is True
    assert alembic_include_object(fk, fk.name, "foreign_key_constraint", False, None) is True


def test_real_base_metadata_excludes_user_stub_and_includes_module3_tables() -> None:
    import caliber_api.models  # noqa: F401
    from caliber_api.db import Base

    assert "user" in Base.metadata.tables
    assert {"resumes", "job_descriptions", "interviews"}.issubset(Base.metadata.tables.keys())

    user_table = Base.metadata.tables["user"]
    assert alembic_include_object(user_table, "user", "table", False, None) is False

    for table_name in ("resumes", "job_descriptions", "interviews"):
        table = Base.metadata.tables[table_name]
        assert alembic_include_object(table, table_name, "table", False, None) is True
