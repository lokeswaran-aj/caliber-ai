"""LiveKit AgentServer entrypoint wiring Sarvam STT/LLM/TTS, web rooms, and local export."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from livekit.agents import (
    AgentServer,
    AgentSession,
    CloseEvent,
    JobContext,
    cli,
    inference,
    room_io,
)
from livekit.agents.voice.recorder_io import RecorderAudioInput, RecorderIO
from livekit.plugins import sarvam

from caliber_agent.agents import IntroAgent
from caliber_agent.api_client import (
    AgentRestartedError,
    InternalApiClient,
    InterviewAlreadyCompletedError,
    NotOwnerError,
)
from caliber_agent.config import AgentSettings, get_settings
from caliber_agent.fixtures import load_interview_brief
from caliber_agent.reconnect import ReconnectGraceController
from caliber_agent.recording import export_session_recording
from caliber_agent.state import InterviewState
from caliber_shared.schemas.brief import sanitize_stt_keyterms

logger = logging.getLogger("caliber_agent")

CANDIDATE_JOIN_TIMEOUT_SECONDS = 45.0


@dataclass
class WebJobTracker:
    """Job-level lifecycle state independent of ``ctx.primary_session``."""

    interview_id: str
    room_name: str
    started_confirmed: bool = False
    ended_notified: bool = False
    state: InterviewState | None = None
    close_reason: str = "completed"


server = AgentServer()
_LOCAL_RECORDERS: dict[str, RecorderIO] = {}
_ACTIVE_WEB_JOBS: dict[str, WebJobTracker] = {}


def _job_tracker_key(ctx: JobContext) -> str:
    raw_id = (getattr(getattr(ctx, "job", None), "id", None) or "").strip()
    return raw_id or f"ctx-{id(ctx)}"


def _build_api_client(settings: AgentSettings) -> InternalApiClient:
    return InternalApiClient(
        api_base_url=settings.api_base_url,
        internal_api_secret=settings.internal_api_secret,
    )


def _parse_job_metadata(raw_metadata: str | None) -> tuple[str | None, str | None]:
    """Parse ``{interview_id, candidate_user_id}`` from LiveKit dispatch metadata."""
    if not raw_metadata or not raw_metadata.strip():
        return None, None
    try:
        data = json.loads(raw_metadata)
    except ValueError:
        logger.warning("Ignoring non-JSON LiveKit job metadata; falling back to local fixture.")
        return None, None
    if not isinstance(data, dict):
        return None, None

    raw_iv = data.get("interview_id")
    raw_user = data.get("candidate_user_id")
    interview_id = str(raw_iv).strip() if raw_iv else None
    candidate_user_id = str(raw_user).strip() if raw_user else None
    return interview_id or None, candidate_user_id or None


async def _safe_delete_room(ctx: JobContext) -> None:
    try:
        await ctx.delete_room()
    except Exception as exc:
        logger.warning("Best-effort ctx.delete_room() failed: %s", exc)


async def _notify_ended_once(
    tracker: WebJobTracker,
    api_client: InternalApiClient,
    *,
    reason: str,
    duration_sec: float | None = None,
    final_phase: str | None = None,
) -> None:
    if tracker.ended_notified:
        return
    succeeded = await api_client.notify_interview_ended(
        tracker.interview_id,
        reason=reason,
        room_name=tracker.room_name,
        duration_sec=duration_sec,
        final_phase=final_phase,
    )
    if succeeded:
        tracker.ended_notified = True


async def _handle_handshake_error(
    ctx: JobContext,
    tracker: WebJobTracker,
    api_client: InternalApiClient,
    exc: Exception,
    *,
    stage: str,
    failure_reason: str,
) -> None:
    """Apply the deterministic ownership-error policy for ``/context`` and ``/started``."""
    if isinstance(exc, AgentRestartedError):
        logger.warning(
            "Agent job restarted mid-call on %s for interview %s; closing cleanly.",
            stage,
            tracker.interview_id,
        )
        await _notify_ended_once(tracker, api_client, reason="agent_restart_rejected")
        await _safe_delete_room(ctx)
        ctx.shutdown(reason="agent_restart_rejected")
        return

    if isinstance(exc, (NotOwnerError, InterviewAlreadyCompletedError)):
        logger.info(
            "Ignoring stale/completed %s for interview %s: %s",
            stage,
            tracker.interview_id,
            exc,
        )
        ctx.shutdown(reason="not_owner_or_completed")
        return

    logger.error("Failed %s for interview %s: %s", stage, tracker.interview_id, exc)
    await _safe_delete_room(ctx)
    ctx.shutdown(reason=failure_reason)


async def _attach_local_recorder(
    session: AgentSession[InterviewState],
    ctx: JobContext,
) -> None:
    """Attach a local-only RecorderIO before the first greeting when audio I/O is active.

    Keeps audio recording 100% local (no LiveKit Cloud observability uploads) across `dev`,
    `start`, `console`, and audio debugger modes while avoiding double-wrapping under
    `console --record`.
    """
    if session.input.audio is None or session.output.audio is None:
        return
    if isinstance(session.input.audio, RecorderAudioInput):
        return

    recorder = RecorderIO(agent_session=session)
    session.input.audio = recorder.record_input(session.input.audio)
    session.output.audio = recorder.record_output(session.output.audio)
    await recorder.start(output_path=ctx.session_directory / "audio.ogg")
    _LOCAL_RECORDERS[session.userdata.session_id] = recorder


def _build_session_id(ctx: JobContext) -> str:
    """Create a chronologically sortable, filesystem-safe session ID for local exports."""
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    raw_job_id = (ctx.job.id or "").strip()
    safe_suffix = re.sub(r"[^a-zA-Z0-9_-]+", "-", raw_job_id).strip("-")
    if not safe_suffix:
        safe_suffix = uuid4().hex[:8]
    return f"{stamp}_{safe_suffix}"


def _resolve_tts_speaker(settings: AgentSettings) -> str:
    """Return the configured Sarvam TTS speaker or our inline default voice."""
    return settings.sarvam_tts_speaker.strip() or "sanchita_en_social"


def build_voice_session(
    settings: AgentSettings,
    state: InterviewState,
) -> tuple[AgentSession[InterviewState], sarvam.TTS]:
    """Construct the Sarvam + LiveKit AgentSession for an interview."""
    if not settings.sarvam_api_key:
        raise RuntimeError(
            "SARVAM_API_KEY is missing. Set it in the repo-root .env file before running."
        )

    stt_keyterms = sanitize_stt_keyterms(state.brief.keyterms) or None
    stt = sarvam.STTRealtime(
        model="saaras:v4",
        language="en-IN",
        stream_type="fast",
        mode="transcribe",
        endpointing="vad",
        vad_min_silence_ms=250,
        vad_min_speech_ms=250,
        vad_sot_threshold=0.7,
        keyterms=stt_keyterms,
        api_key=settings.sarvam_api_key,
    )
    llm = sarvam.LLM(
        model="sarvam-105b-conversations",
        api_key=settings.sarvam_api_key,
    )
    tts = sarvam.TTS(
        model="bulbul:v4-flash",
        target_language_code="en-IN",
        speaker=_resolve_tts_speaker(settings),
        output_audio_codec="linear16",
        min_buffer_size=30,
        pace=1.1,
        api_key=settings.sarvam_api_key,
    )
    vad = inference.VAD(
        model="silero",
        activation_threshold=0.65,
        min_speech_duration=0.15,
        min_silence_duration=0.5,
    )

    session = AgentSession[InterviewState](
        stt=stt,
        vad=vad,
        llm=llm,
        tts=tts,
        userdata=state,
        turn_handling={
            "turn_detection": inference.TurnDetector(version="v1-mini"),
            "endpointing": {
                "min_delay": 1.1,
                "max_delay": 3.5,
            },
            "interruption": {
                "mode": "vad",
                "min_words": 2,
                "false_interruption_timeout": 1.5,
            },
        },
    )
    return session, tts


async def on_session_end(ctx: JobContext) -> None:
    """Notify FastAPI ``/ended`` first (for web calls), then export local audio & transcript."""
    settings = get_settings()
    tracker = _ACTIVE_WEB_JOBS.pop(_job_tracker_key(ctx), None)

    # Notify FastAPI BEFORE slow local MP3 downmix and independently of ctx.primary_session.
    if tracker is not None and tracker.started_confirmed and not tracker.ended_notified:
        duration_sec = (
            max(0.0, tracker.state.clock() - tracker.state.started_at)
            if tracker.state is not None
            else None
        )
        final_phase = tracker.state.phase if tracker.state is not None else None
        await _notify_ended_once(
            tracker,
            _build_api_client(settings),
            reason=tracker.close_reason,
            duration_sec=duration_sec,
            final_phase=final_phase,
        )

    try:
        session = ctx.primary_session
    except RuntimeError:
        logger.warning("Session ended before primary AgentSession started; skipping export.")
        return

    state = session.userdata
    if not isinstance(state, InterviewState):
        logger.warning("Session userdata is not InterviewState; skipping export.")
        return

    recorder = _LOCAL_RECORDERS.pop(state.session_id, None)
    if recorder is not None:
        await recorder.aclose()

    report = ctx.make_session_report(session)
    if recorder is not None and report.audio_recording_path is None:
        report.audio_recording_path = recorder.output_path
        report.audio_recording_started_at = recorder.recording_started_at
        if recorder.recording_started_at is not None:
            report.duration = report.timestamp - recorder.recording_started_at

    result = await asyncio.to_thread(
        export_session_recording,
        report=report,
        state=state,
        runs_dir=settings.resolved_runs_dir(),
    )
    logger.info(
        "Interview session exported",
        extra={
            "session_id": state.session_id,
            "interview_id": state.interview_id,
            "export_json": str(result.export_json_path),
            "audio_file": (str(result.audio_file_path) if result.audio_file_path else None),
            "turn_count": len(result.payload["turns"]),
            "duration_sec": result.payload["duration_sec"],
        },
    )


async def _run_standalone_session(ctx: JobContext, settings: AgentSettings) -> None:
    """Local fixture fallback for ``lk agent console`` and ``lk agent debugger``."""
    brief, fixture_source = load_interview_brief(settings.resolved_fixture_path())
    session_id = _build_session_id(ctx)
    state = InterviewState(brief=brief, session_id=session_id)

    session, tts = build_voice_session(settings, state)
    tts.prewarm()

    logger.info(
        "Starting Caliber AI standalone interview session",
        extra={
            "session_id": session_id,
            "brief_id": brief.brief_id,
            "fixture_source": fixture_source,
            "role_title": brief.role_title,
            "topic_count": state.total_topics,
            "tts_speaker": _resolve_tts_speaker(settings),
        },
    )

    @session.on("close")
    def _on_session_close(ev: CloseEvent) -> None:
        ctx.shutdown(reason=ev.reason.value)

    try:
        await session.start(
            agent=IntroAgent(
                state=state,
                on_ready=lambda: _attach_local_recorder(session, ctx),
            ),
            room=ctx.room,
            room_options=room_io.RoomOptions(delete_room_on_close=True),
            record=False,
        )
    except BaseException:
        recorder = _LOCAL_RECORDERS.pop(state.session_id, None)
        if recorder is not None:
            await recorder.aclose()
        raise


async def _run_web_interview_session(
    ctx: JobContext,
    settings: AgentSettings,
    *,
    interview_id: str,
    candidate_user_id: str | None,
) -> None:
    """Live web interview lifecycle with ownership checks, pre-build, and 60s reconnect grace."""
    process_nonce = uuid4().hex[:12]
    job_id = (getattr(ctx.job, "id", None) or "").strip() or uuid4().hex[:12]
    room_name = (getattr(getattr(ctx.job, "room", None), "name", None) or "").strip() or (
        getattr(ctx.room, "name", None) or ""
    ).strip()
    api_client = _build_api_client(settings)
    tracker = WebJobTracker(interview_id=interview_id, room_name=room_name)
    _ACTIVE_WEB_JOBS[_job_tracker_key(ctx)] = tracker

    if not candidate_user_id or not room_name:
        logger.error(
            "Missing candidate_user_id or room_name in dispatched job for interview %s",
            interview_id,
        )
        await _safe_delete_room(ctx)
        ctx.shutdown(reason="invalid_job_metadata")
        return

    # 1. Fetch & validate InterviewBrief with ownership check (row stays 'ready').
    try:
        brief = await api_client.fetch_interview_context(
            interview_id,
            room_name=room_name,
            job_id=job_id,
            nonce=process_nonce,
        )
    except Exception as exc:
        await _handle_handshake_error(
            ctx,
            tracker,
            api_client,
            exc,
            stage="/context",
            failure_reason="context_fetch_failed",
        )
        return

    # 2. Pre-build InterviewState, AgentSession, tts.prewarm(), and attach handlers BEFORE /started.
    try:
        session_id = _build_session_id(ctx)
        state = InterviewState(brief=brief, session_id=session_id, interview_id=interview_id)
        tracker.state = state
        session, tts = build_voice_session(settings, state)
        tts.prewarm()

        max_duration_seconds = (brief.target_duration_min + 15) * 60.0
        controller = ReconnectGraceController(
            room=ctx.room,
            session=session,
            state=state,
            candidate_identity=candidate_user_id,
            grace_seconds=settings.reconnect_grace_seconds,
            max_duration_seconds=max_duration_seconds,
        )
        controller.attach()

        @session.on("close")
        def _on_session_close(ev: CloseEvent) -> None:
            tracker.close_reason = ev.reason.value
            ctx.shutdown(reason=ev.reason.value)
    except Exception as exc:
        logger.exception(
            "Failed to pre-build voice session for interview %s: %s", interview_id, exc
        )
        await _safe_delete_room(ctx)
        ctx.shutdown(reason="session_build_failed")
        return

    # 3. Connect and wait for the candidate participant before claiming /started.
    try:
        await ctx.connect()
        await asyncio.wait_for(
            ctx.wait_for_participant(identity=candidate_user_id),
            timeout=CANDIDATE_JOIN_TIMEOUT_SECONDS,
        )
    except Exception as exc:
        logger.warning(
            "Candidate %s failed to join room %s within timeout: %s",
            candidate_user_id,
            room_name,
            exc,
        )
        await _safe_delete_room(ctx)
        ctx.shutdown(reason="candidate_never_joined")
        return

    # 4. Atomic /started handshake (ready -> in_progress, idempotent on same job_id + nonce).
    try:
        await api_client.mark_interview_started(
            interview_id,
            room_name=room_name,
            job_id=job_id,
            nonce=process_nonce,
        )
    except Exception as exc:
        await _handle_handshake_error(
            ctx,
            tracker,
            api_client,
            exc,
            stage="/started",
            failure_reason="started_handshake_failed",
        )
        return

    tracker.started_confirmed = True
    logger.info(
        "Started live Caliber AI web interview",
        extra={
            "interview_id": interview_id,
            "room_name": room_name,
            "session_id": session_id,
            "role_title": brief.role_title,
            "topic_count": state.total_topics,
        },
    )

    # 5. Guarded live execution: any failure post-/started MUST close recorder, /ended, and room.
    try:
        controller.activate()
        await session.start(
            agent=IntroAgent(
                state=state,
                on_ready=lambda: _attach_local_recorder(session, ctx),
            ),
            room=ctx.room,
            session_host=False,
            room_options=room_io.RoomOptions(
                close_on_disconnect=False,
                delete_room_on_close=True,
                participant_identity=candidate_user_id,
                text_input=False,
            ),
            record=False,
        )
    except BaseException:
        controller.cancel_timers()
        recorder = _LOCAL_RECORDERS.pop(state.session_id, None)
        if recorder is not None:
            await recorder.aclose()
        await _notify_ended_once(
            tracker,
            api_client,
            reason="agent_runtime_error",
            duration_sec=max(0.0, state.clock() - state.started_at),
            final_phase=state.phase,
        )
        await _safe_delete_room(ctx)
        raise


@server.rtc_session(agent_name=get_settings().livekit_agent_name, on_session_end=on_session_end)
async def interview_session(ctx: JobContext) -> None:
    """Entrypoint for each LiveKit interview room, console session, or debugger run."""
    settings = get_settings()
    interview_id, candidate_user_id = _parse_job_metadata(getattr(ctx.job, "metadata", None))
    if interview_id:
        await _run_web_interview_session(
            ctx,
            settings,
            interview_id=interview_id,
            candidate_user_id=candidate_user_id,
        )
        return
    await _run_standalone_session(ctx, settings)


def main() -> None:
    """Run the Caliber AI LiveKit agent CLI (console, dev, start)."""
    cli.run_app(server)


if __name__ == "__main__":
    main()
