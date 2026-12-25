"""Tests for Alembic Better Auth table exclusion filters in caliber_api.db."""

from __future__ import annotations

import pytest
from sqlalchemy import Column, ForeignKey, Index, MetaData, String, Table

from caliber_api.db import (
    BETTER_AUTH_TABLES,
    alembic_include_name,
    alembic_include_object,
)


@pytest.mark.parametrize("table_name", sorted(BETTER_AUTH_TABLES))
def test_include_name_excludes_better_auth_tables_and_children(table_name: str) -> None:
    assert alembic_include_name(table_name, "table", {}) is False
    assert alembic_include_name("id", "column", {"table_name": table_name}) is False
    assert alembic_include_name("idx_foo", "index", {"table_name": table_name}) is False


@pytest.mark.parametrize("table_name", ["resumes", "interviews", "transcript_turns"])
def test_include_name_allows_app_tables(table_name: str) -> None:
    assert alembic_include_name(table_name, "table", {}) is True
    assert alembic_include_name("id", "column", {"table_name": table_name}) is True


@pytest.mark.parametrize("reflected", [True, False])
@pytest.mark.parametrize("table_name", sorted(BETTER_AUTH_TABLES))
def test_include_object_excludes_better_auth_tables_whether_reflected_or_stub(
    table_name: str,
    reflected: bool,
) -> None:
    metadata = MetaData()
    table = Table(table_name, metadata, Column("id", String, primary_key=True))
    idx = Index(f"ix_{table_name}_id", table.c.id)

    assert alembic_include_object(table, table_name, "table", reflected, None) is False
    assert alembic_include_object(idx, idx.name, "index", reflected, None) is False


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
