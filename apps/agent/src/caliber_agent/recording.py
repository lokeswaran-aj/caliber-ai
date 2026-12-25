"""Session recording & timestamped transcript export for Caliber AI.

Converts LiveKit's SessionReport + code-owned InterviewState events into a local run folder:
  .local_runs/<session_id>/
    ├── recording.ogg         (copied mixed user + interviewer audio, when captured)
    └── session_export.json   (turns + topic boundary events synced to audio 0.0s)
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from livekit.agents.llm import ChatContext, ChatMessage

from caliber_agent.state import InterviewState, TopicEvent

_ROLE_TO_SPEAKER = {
    "user": "candidate",
    "assistant": "interviewer",
}


class SessionReportLike(Protocol):
    """Minimal protocol matching LiveKit's SessionReport (easy to unit-test without LiveKit I/O)."""

    job_id: str
    room: str
    chat_history: ChatContext
    audio_recording_path: Path | str | None
    audio_recording_started_at: float | None
    started_at: float | None
    timestamp: float
    duration: float | None


@dataclass(slots=True)
class SessionExportResult:
    """Paths and serialized payload written for a completed interview session."""

    run_dir: Path
    export_json_path: Path
    audio_file_path: Path | None
    payload: dict[str, Any]


def compute_offset(timestamp: float | None, *, origin: float) -> float:
    """Compute a non-negative offset in seconds relative to recording/session start."""
    if timestamp is None:
        return 0.0
    return round(max(0.0, timestamp - origin), 3)


def resolve_topic_at(timestamp: float, events: list[TopicEvent]) -> str | None:
    """Determine which technical topic was active at the given epoch timestamp."""
    active_topic_id: str | None = None
    for ev in events:
        if ev.timestamp > timestamp:
            break
        if ev.event_type == "topic_start":
            active_topic_id = ev.topic_id
        elif ev.event_type == "topic_end" or (
            ev.event_type == "phase_change" and ev.phase != "technical"
        ):
            active_topic_id = None
    return active_topic_id


def _copy_audio_file(source: Path | str | None, run_dir: Path) -> Path | None:
    """Copy a non-empty recorded audio file into run_dir, returning its new path or None."""
    if source is None:
        return None
    src_path = Path(source)
    if not src_path.is_file() or src_path.stat().st_size == 0:
        return None

    suffix = src_path.suffix or ".ogg"
    dest_path = run_dir / f"recording{suffix}"
    if src_path.resolve() != dest_path.resolve():
        shutil.copy2(src_path, dest_path)
    return dest_path


def _extract_turns(
    chat_history: ChatContext,
    *,
    origin: float,
    events: list[TopicEvent],
) -> list[dict[str, Any]]:
    """Extract candidate/interviewer speech turns with audio-synced timestamps and topic IDs."""
    turns: list[dict[str, Any]] = []
    for item in chat_history.items:
        if not isinstance(item, ChatMessage):
            continue
        speaker = _ROLE_TO_SPEAKER.get(item.role)
        if speaker is None:
            continue

        content = (item.text_content or "").strip()
        if not content:
            continue

        metrics = item.metrics or {}
        raw_start = metrics.get("started_speaking_at")
        if raw_start is None:
            raw_start = item.created_at
        raw_end = metrics.get("stopped_speaking_at")
        if raw_end is None:
            raw_end = raw_start

        start_offset = compute_offset(raw_start, origin=origin)
        end_offset = max(start_offset, compute_offset(raw_end, origin=origin))

        turn: dict[str, Any] = {
            "turn_index": len(turns),
            "speaker": speaker,
            "content": content,
            "start_offset_sec": start_offset,
            "end_offset_sec": end_offset,
            "topic_id": resolve_topic_at(raw_start, events),
            "interrupted": bool(item.interrupted),
        }
        llm_ttft = metrics.get("llm_node_ttft")
        if llm_ttft is not None:
            turn["llm_ttft_sec"] = round(float(llm_ttft), 3)
        turns.append(turn)
    return turns


def export_session_recording(
    *,
    report: SessionReportLike,
    state: InterviewState,
    runs_dir: Path,
    audio_path: Path | str | None = None,
    audio_started_at: float | None = None,
) -> SessionExportResult:
    """Persist mixed call audio and timestamp-synced session_export.json under runs_dir."""
    run_dir = runs_dir / state.session_id
    run_dir.mkdir(parents=True, exist_ok=True)

    resolved_audio_started_at = (
        audio_started_at if audio_started_at is not None else report.audio_recording_started_at
    )
    origin = (
        resolved_audio_started_at
        if resolved_audio_started_at is not None
        else (report.started_at if report.started_at is not None else state.started_at)
    )

    ended_at = report.timestamp
    duration_sec = (
        round(max(0.0, float(report.duration)), 3)
        if report.duration is not None
        else compute_offset(ended_at, origin=origin)
    )

    source_audio = audio_path if audio_path is not None else report.audio_recording_path
    copied_audio = _copy_audio_file(source_audio, run_dir)

    exported_events = [
        {
            "event_type": ev.event_type,
            "phase": ev.phase,
            "topic_id": ev.topic_id,
            "offset_sec": compute_offset(ev.timestamp, origin=origin),
            "summary": ev.summary,
        }
        for ev in state.events
    ]

    turns = _extract_turns(report.chat_history, origin=origin, events=state.events)

    payload: dict[str, Any] = {
        "session_id": state.session_id,
        "job_id": report.job_id,
        "room_name": report.room,
        "brief_id": state.brief.brief_id,
        "candidate_name": state.brief.candidate_name,
        "role_title": state.brief.role_title,
        "started_at": origin,
        "ended_at": ended_at,
        "audio_recording_started_at": resolved_audio_started_at,
        "duration_sec": duration_sec,
        "audio_file": copied_audio.name if copied_audio is not None else None,
        "topic_summaries": dict(state.topic_summaries),
        "events": exported_events,
        "turns": turns,
    }

    export_json_path = run_dir / "session_export.json"
    export_json_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    return SessionExportResult(
        run_dir=run_dir,
        export_json_path=export_json_path,
        audio_file_path=copied_audio,
        payload=payload,
    )
