"""LiveKit AgentServer entrypoint wiring Sarvam STT/LLM/TTS and session export."""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import UTC, datetime
from uuid import uuid4

from dotenv import load_dotenv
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
from caliber_agent.config import AgentSettings, find_workspace_root, get_settings
from caliber_agent.fixtures import load_interview_brief
from caliber_agent.recording import export_session_recording
from caliber_agent.state import InterviewState

# Ensure repo-root .env is loaded for both AgentSettings and LiveKit CLI credentials.
load_dotenv(find_workspace_root() / ".env")

logger = logging.getLogger("caliber_agent")

server = AgentServer()
_LOCAL_RECORDERS: dict[str, RecorderIO] = {}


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


def build_voice_session(
    settings: AgentSettings,
    state: InterviewState,
) -> tuple[AgentSession[InterviewState], sarvam.TTS]:
    """Construct the Sarvam + LiveKit AgentSession for an interview."""
    if not settings.sarvam_api_key:
        raise RuntimeError(
            "SARVAM_API_KEY is missing. Set it in the repo-root .env file before running."
        )

    # Sarvam saaras:v4 caps continuous utterances with an internal `is_hard_cut: true`
    # around 15-18s, which livekit-plugins-sarvam emits as END_OF_SPEECH when
    # turn_detection="stt". Keeping endpointing="vad" lets Sarvam finalize chunks
    # cleanly while LiveKit's Silero VAD + TurnDetector below owns turn boundaries.
    # Tighter VAD thresholds (0.7 / 250ms) suppress clicks, coughs, and short blips
    # that otherwise trigger phantom "Yeah."/"Yes."/"Okay." hallucinations.
    stt = sarvam.STTRealtime(
        model="saaras:v4",
        language="en-IN",
        stream_type="fast",
        mode="transcribe",
        endpointing="vad",
        vad_min_silence_ms=250,
        vad_min_speech_ms=250,
        vad_sot_threshold=0.7,
        keyterms=state.brief.keyterms or None,
        api_key=settings.sarvam_api_key,
    )
    llm = sarvam.LLM(
        model="sarvam-105b-conversations",
        api_key=settings.sarvam_api_key,
    )
    tts = sarvam.TTS(
        model="bulbul:v4-flash",
        target_language_code="en-IN",
        speaker=settings.sarvam_tts_speaker.strip() or "sanchita_en_social",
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
            # Pin local v1-mini so dev, console, and self-hosted start behave identically.
            "turn_detection": inference.TurnDetector(version="v1-mini"),
            "endpointing": {
                # Give Sarvam STT enough tail time (~0.7-1.0s) to emit its final chunk
                # even after an 18s hard cut, while waiting up to 3.5s on mid-thought pauses.
                "min_delay": 1.1,
                "max_delay": 3.5,
            },
            "interruption": {
                "enabled": True,
                "mode": "vad",
                "min_duration": 0.5,
                "min_words": 2,
                "false_interruption_timeout": 1.5,
                "resume_false_interruption": True,
            },
        },
    )
    return session, tts


async def on_session_end(ctx: JobContext) -> None:
    """Export synced transcript, topic events, and mono MP3 audio after session shutdown."""
    try:
        session = ctx.primary_session
    except RuntimeError:
        logger.warning(
            "Session ended before primary AgentSession started; skipping export."
        )
        return

    state = session.userdata
    if not isinstance(state, InterviewState):
        logger.warning("Session userdata is not InterviewState; skipping export.")
        return

    settings = get_settings()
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
            "export_json": str(result.export_json_path),
            "audio_file": (
                str(result.audio_file_path) if result.audio_file_path else None
            ),
            "turn_count": len(result.payload["turns"]),
            "duration_sec": result.payload["duration_sec"],
        },
    )


@server.rtc_session(on_session_end=on_session_end)
async def interview_session(ctx: JobContext) -> None:
    """Entrypoint for each LiveKit interview room, console session, or debugger run."""
    settings = get_settings()
    brief, fixture_source = load_interview_brief(settings.resolved_fixture_path())
    session_id = _build_session_id(ctx)
    state = InterviewState(brief=brief, session_id=session_id)

    session, tts = build_voice_session(settings, state)
    tts.prewarm()

    logger.info(
        "Starting Caliber AI interview session",
        extra={
            "session_id": session_id,
            "brief_id": brief.brief_id,
            "fixture_source": fixture_source,
            "role_title": brief.role_title,
            "topic_count": state.total_topics,
            "keyterm_count": len(brief.keyterms),
            "stt_model": session.stt.model if session.stt else None,
            "llm_model": session.llm.model if session.llm else None,
            "tts_model": tts.model,
            "tts_speaker": settings.sarvam_tts_speaker.strip()
            or "sanchita_en_social",
            "vad_model": session.vad.model if session.vad else None,
        },
    )

    @session.on("close")
    def _on_session_close(ev: CloseEvent) -> None:
        # Ensure `console` (which has no room to delete) exits cleanly after `end_interview`.
        ctx.shutdown(reason=ev.reason.value)

    try:
        await session.start(
            agent=IntroAgent(
                state=state,
                on_ready=lambda: _attach_local_recorder(session, ctx),
            ),
            room=ctx.room,
            room_options=room_io.RoomOptions(delete_room_on_close=True),
            # Disable SDK Cloud observability uploads; local RecorderIO captures audio directly.
            record=False,
        )
    except BaseException:
        recorder = _LOCAL_RECORDERS.pop(state.session_id, None)
        if recorder is not None:
            await recorder.aclose()
        raise


def main() -> None:
    """Run the Caliber AI LiveKit agent CLI (console, dev, start)."""
    cli.run_app(server)


if __name__ == "__main__":
    main()
