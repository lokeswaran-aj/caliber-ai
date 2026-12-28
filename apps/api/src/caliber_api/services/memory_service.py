"""Cross-session mistake memory persistence, deduplication, and planning lookup."""

from __future__ import annotations

import re
from dataclasses import dataclass
from uuid import UUID, uuid4

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from caliber_api.models import MemoryStatus, UserMemory
from caliber_api.models.common import utcnow
from caliber_shared.schemas import InterviewReportData, MemoryProbe

MAX_ACTIVE_MEMORIES_FOR_PLAN = 5

_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "at",
        "by",
        "for",
        "from",
        "in",
        "into",
        "of",
        "on",
        "or",
        "the",
        "to",
        "under",
        "with",
    }
)


@dataclass(slots=True)
class MemorySyncSummary:
    """Counts of memories created, reinforced, or resolved by a completed interview report."""

    created: int = 0
    reinforced: int = 0
    resolved: int = 0


def normalize_memory_topic(topic: str) -> str:
    """Normalize a memory topic title into a stable lowercase deduplication key."""
    cleaned = _NON_ALNUM_RE.sub(" ", topic.lower()).strip()
    return " ".join(cleaned.split())[:160]


def _significant_tokens(normalized_topic: str) -> set[str]:
    return {tok for tok in normalized_topic.split() if len(tok) >= 2 and tok not in _STOPWORDS}


def are_topics_similar(norm_a: str, norm_b: str) -> bool:
    """Return True when two normalized memory topics represent the same underlying concept."""
    if not norm_a or not norm_b:
        return False
    if norm_a == norm_b:
        return True
    tokens_a = _significant_tokens(norm_a)
    tokens_b = _significant_tokens(norm_b)
    if len(tokens_a) < 2 or len(tokens_b) < 2:
        return False
    overlap = len(tokens_a & tokens_b)
    union = len(tokens_a | tokens_b)
    return union > 0 and (overlap / union) >= 0.6


def _parse_uuid(raw: str | None) -> UUID | None:
    if not raw:
        return None
    try:
        return UUID(raw.strip())
    except (ValueError, AttributeError):
        return None


async def load_active_memory_probes(
    session: AsyncSession,
    user_id: str,
    *,
    limit: int = MAX_ACTIVE_MEMORIES_FOR_PLAN,
) -> list[MemoryProbe]:
    """Load the candidate's highest-priority active memories for interview planning."""
    rows = (
        await session.scalars(
            select(UserMemory)
            .where(
                UserMemory.user_id == user_id,
                UserMemory.status == MemoryStatus.ACTIVE.value,
            )
            .order_by(UserMemory.occurrence_count.desc(), UserMemory.updated_at.desc())
            .limit(limit)
        )
    ).all()

    return [
        MemoryProbe(
            memory_id=str(row.id),
            topic=row.topic,
            past_mistake=row.past_mistake,
            expected_mastery=row.expected_mastery,
        )
        for row in rows
    ]


async def sync_memories_from_report(
    session: AsyncSession,
    *,
    user_id: str,
    interview_id: UUID,
    report_data: InterviewReportData,
) -> MemorySyncSummary:
    """Persist memory resolutions and newly extracted technical gaps atomically & idempotently."""
    summary = MemorySyncSummary()
    if not report_data.memory_resolutions and not report_data.extracted_memories:
        return summary

    now = utcnow()
    existing_rows = list(
        (
            await session.scalars(
                select(UserMemory)
                .where(
                    UserMemory.user_id == user_id,
                    or_(
                        UserMemory.status == MemoryStatus.ACTIVE.value,
                        UserMemory.resolved_interview_id == interview_id,
                        UserMemory.last_seen_interview_id == interview_id,
                    ),
                )
                .order_by(UserMemory.updated_at.desc())
                .with_for_update()
            )
        ).all()
    )

    by_id: dict[UUID, UserMemory] = {row.id: row for row in existing_rows}
    active_rows: list[UserMemory] = [
        row for row in existing_rows if row.status == MemoryStatus.ACTIVE.value
    ]
    resolved_norms: set[str] = set()
    touched_ids: set[UUID] = set()

    # 1. Process resolutions for probed past mistakes.
    for resolution in report_data.memory_resolutions:
        target: UserMemory | None = None
        parsed_id = _parse_uuid(resolution.memory_id)
        if parsed_id is not None:
            target = by_id.get(parsed_id)

        res_norm = normalize_memory_topic(resolution.topic)
        if target is None and res_norm:
            for candidate in active_rows:
                if are_topics_similar(res_norm, candidate.normalized_topic):
                    target = candidate
                    break

        if target is None or target.status == MemoryStatus.DISMISSED.value:
            continue

        touched_ids.add(target.id)
        if resolution.resolved:
            was_already_resolved_here = (
                target.status == MemoryStatus.RESOLVED.value
                and target.resolved_interview_id == interview_id
            )
            target.status = MemoryStatus.RESOLVED.value
            target.resolved_interview_id = interview_id
            target.resolved_at = target.resolved_at or now
            target.last_seen_interview_id = interview_id
            target.last_seen_at = now
            target.updated_at = now
            resolved_norms.add(target.normalized_topic)
            if res_norm:
                resolved_norms.add(res_norm)
            active_rows = [row for row in active_rows if row.id != target.id]
            if not was_already_resolved_here:
                summary.resolved += 1
        else:
            if target.last_seen_interview_id != interview_id:
                target.occurrence_count = max(1, target.occurrence_count) + 1
                summary.reinforced += 1
            target.status = MemoryStatus.ACTIVE.value
            target.resolved_interview_id = None
            target.resolved_at = None
            target.last_seen_interview_id = interview_id
            target.last_seen_at = now
            target.updated_at = now
            if target not in active_rows:
                active_rows.append(target)

    # 2. Upsert newly extracted technical gaps (deduplicated against active & just-resolved).
    for finding in report_data.extracted_memories:
        topic_clean = finding.topic.strip()[:160]
        norm = normalize_memory_topic(topic_clean)
        if not topic_clean or not norm:
            continue
        if any(are_topics_similar(norm, resolved_norm) for resolved_norm in resolved_norms):
            continue

        matched: UserMemory | None = None
        for candidate in active_rows:
            if are_topics_similar(norm, candidate.normalized_topic):
                matched = candidate
                break

        if matched is not None:
            matched.past_mistake = finding.past_mistake
            matched.expected_mastery = finding.expected_mastery
            if matched.last_seen_interview_id != interview_id and matched.id not in touched_ids:
                matched.occurrence_count = max(1, matched.occurrence_count) + 1
                summary.reinforced += 1
            matched.last_seen_interview_id = interview_id
            matched.last_seen_at = now
            matched.updated_at = now
            touched_ids.add(matched.id)
            continue

        new_memory = UserMemory(
            id=uuid4(),
            user_id=user_id,
            source_interview_id=interview_id,
            last_seen_interview_id=interview_id,
            topic=topic_clean,
            normalized_topic=norm,
            past_mistake=finding.past_mistake,
            expected_mastery=finding.expected_mastery,
            status=MemoryStatus.ACTIVE.value,
            occurrence_count=1,
            last_seen_at=now,
            created_at=now,
            updated_at=now,
        )
        session.add(new_memory)
        active_rows.append(new_memory)
        by_id[new_memory.id] = new_memory
        touched_ids.add(new_memory.id)
        summary.created += 1

    return summary
