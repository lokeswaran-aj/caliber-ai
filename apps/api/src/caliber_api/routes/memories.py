"""Authenticated REST endpoints for viewing and managing cross-session interview memories."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Response, status
from pydantic import BaseModel
from sqlalchemy import case, func, select
from sqlalchemy.orm import aliased

from caliber_api.auth import CurrentUserDep
from caliber_api.db import DbSessionDep
from caliber_api.errors import APIError
from caliber_api.models import Interview, MemoryStatus, UserMemory, utcnow
from caliber_api.routes.intake_helpers import get_owned_or_404

router = APIRouter(prefix="/api/memories", tags=["memories"])

MemoryStatusLiteral = Literal["active", "resolved", "dismissed"]


class UserMemoryResponse(BaseModel):
    """Candidate-facing cross-session mistake memory item."""

    id: UUID
    topic: str
    past_mistake: str
    expected_mastery: str
    status: MemoryStatusLiteral
    occurrence_count: int
    source_interview_id: UUID | None = None
    source_role_title: str | None = None
    source_company_name: str | None = None
    resolved_interview_id: UUID | None = None
    resolved_role_title: str | None = None
    resolved_company_name: str | None = None
    last_seen_interview_id: UUID | None = None
    last_seen_at: datetime
    resolved_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class MemoryCountsResponse(BaseModel):
    """Aggregate memory progress counters for the authenticated user."""

    active: int = 0
    resolved: int = 0
    dismissed: int = 0
    total: int = 0


class MemoryListResponse(BaseModel):
    """Collection envelope for user memories plus progress counts."""

    items: list[UserMemoryResponse]
    counts: MemoryCountsResponse


class UpdateMemoryRequest(BaseModel):
    """Payload for manually transitioning a memory's status."""

    status: MemoryStatusLiteral


def _serialize_memory_row(
    row: UserMemory,
    *,
    source_role_title: str | None = None,
    source_company_name: str | None = None,
    resolved_role_title: str | None = None,
    resolved_company_name: str | None = None,
) -> UserMemoryResponse:
    valid_status: MemoryStatusLiteral = (
        row.status
        if row.status in ("active", "resolved", "dismissed")
        else MemoryStatus.ACTIVE.value
    )  # type: ignore[assignment]
    return UserMemoryResponse(
        id=row.id,
        topic=row.topic,
        past_mistake=row.past_mistake,
        expected_mastery=row.expected_mastery,
        status=valid_status,
        occurrence_count=row.occurrence_count,
        source_interview_id=row.source_interview_id,
        source_role_title=source_role_title,
        source_company_name=source_company_name,
        resolved_interview_id=row.resolved_interview_id,
        resolved_role_title=resolved_role_title,
        resolved_company_name=resolved_company_name,
        last_seen_interview_id=row.last_seen_interview_id,
        last_seen_at=row.last_seen_at,
        resolved_at=row.resolved_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.get("", response_model=MemoryListResponse)
async def list_memories(
    user: CurrentUserDep,
    db: DbSessionDep,
    memory_status: Annotated[MemoryStatusLiteral | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> MemoryListResponse:
    """List cross-session memories owned by the signed-in user with progress counts."""
    count_rows = (
        await db.execute(
            select(UserMemory.status, func.count(UserMemory.id))
            .where(UserMemory.user_id == user.user_id)
            .group_by(UserMemory.status)
        )
    ).all()
    counts_map = {str(st): int(cnt) for st, cnt in count_rows}
    counts = MemoryCountsResponse(
        active=counts_map.get(MemoryStatus.ACTIVE.value, 0),
        resolved=counts_map.get(MemoryStatus.RESOLVED.value, 0),
        dismissed=counts_map.get(MemoryStatus.DISMISSED.value, 0),
        total=sum(counts_map.values()),
    )

    source_iv = aliased(Interview)
    resolved_iv = aliased(Interview)
    status_rank = case(
        (UserMemory.status == MemoryStatus.ACTIVE.value, 0),
        (UserMemory.status == MemoryStatus.RESOLVED.value, 1),
        else_=2,
    )
    stmt = (
        select(
            UserMemory,
            source_iv.role_title.label("source_role_title"),
            source_iv.company_name.label("source_company_name"),
            resolved_iv.role_title.label("resolved_role_title"),
            resolved_iv.company_name.label("resolved_company_name"),
        )
        .outerjoin(source_iv, source_iv.id == UserMemory.source_interview_id)
        .outerjoin(resolved_iv, resolved_iv.id == UserMemory.resolved_interview_id)
        .where(UserMemory.user_id == user.user_id)
    )
    if memory_status is not None:
        stmt = stmt.where(UserMemory.status == memory_status)

    stmt = stmt.order_by(
        status_rank.asc(),
        UserMemory.occurrence_count.desc(),
        UserMemory.updated_at.desc(),
    ).limit(limit)

    rows = (await db.execute(stmt)).all()
    items = [
        _serialize_memory_row(
            r[0],
            source_role_title=r.source_role_title,
            source_company_name=r.source_company_name,
            resolved_role_title=r.resolved_role_title,
            resolved_company_name=r.resolved_company_name,
        )
        for r in rows
    ]
    return MemoryListResponse(items=items, counts=counts)


@router.patch("/{memory_id}", response_model=UserMemoryResponse)
async def update_memory_status(
    memory_id: UUID,
    payload: UpdateMemoryRequest,
    user: CurrentUserDep,
    db: DbSessionDep,
) -> UserMemoryResponse:
    """Update a user memory's status (mark resolved, dismiss, or reactivate)."""
    row = await db.scalar(
        select(UserMemory)
        .where(UserMemory.id == memory_id, UserMemory.user_id == user.user_id)
        .with_for_update()
    )
    if row is None:
        raise APIError(
            status_code=404,
            code="NOT_FOUND",
            message="Memory not found.",
        )

    now = utcnow()
    row.status = payload.status
    if payload.status == MemoryStatus.RESOLVED.value:
        row.resolved_at = row.resolved_at or now
    elif payload.status == MemoryStatus.ACTIVE.value:
        row.resolved_at = None
        row.resolved_interview_id = None
    row.updated_at = now
    await db.commit()

    source_iv = (
        await db.get(Interview, row.source_interview_id)
        if row.source_interview_id is not None
        else None
    )
    resolved_iv = (
        await db.get(Interview, row.resolved_interview_id)
        if row.resolved_interview_id is not None
        else None
    )
    return _serialize_memory_row(
        row,
        source_role_title=source_iv.role_title if source_iv else None,
        source_company_name=source_iv.company_name if source_iv else None,
        resolved_role_title=resolved_iv.role_title if resolved_iv else None,
        resolved_company_name=resolved_iv.company_name if resolved_iv else None,
    )


@router.delete("/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_memory(
    memory_id: UUID,
    user: CurrentUserDep,
    db: DbSessionDep,
) -> Response:
    """Permanently delete a user-owned cross-session memory."""
    row = await get_owned_or_404(db, UserMemory, memory_id, user.user_id, "Memory")
    await db.delete(row)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
