"""Unit tests for ReconnectGraceController and web interview agent lifecycle in server.py."""

from __future__ import annotations

import asyncio
import json
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from livekit import rtc

from caliber_agent import server as server_mod
from caliber_agent.api_client import (
    AgentRestartedError,
    InternalApiError,
    InterviewAlreadyCompletedError,
    NotOwnerError,
)
from caliber_agent.config import AgentSettings
from caliber_agent.fixtures import InterviewBrief
from caliber_agent.reconnect import ReconnectGraceController
from caliber_agent.state import InterviewState


class _FakeEmitter:
    def __init__(self) -> None:
        self._handlers: dict[str, list] = defaultdict(list)

    def on(self, event: str, callback=None):
        if callback is not None:
            self._handlers[event].append(callback)
            return callback

        def _decorator(fn):
            self._handlers[event].append(fn)
            return fn

        return _decorator

    def emit(self, event: str, *args) -> None:
        for fn in list(self._handlers.get(event, [])):
            fn(*args)


class _FakeRoom(_FakeEmitter):
    def __init__(
        self,
        *,
        name: str = "interview-iv1-aaaa",
        connected: bool = True,
        remote_participants: dict[str, object] | None = None,
    ) -> None:
        super().__init__()
        self.name = name
        self._connected = connected
        self.remote_participants = remote_participants if remote_participants is not None else {}

    def isconnected(self) -> bool:
        return self._connected


class _FakeSession(_FakeEmitter):
    def __init__(self, state: InterviewState) -> None:
        super().__init__()
        self.userdata = state
        self.interrupt = MagicMock(return_value=None)
        self.shutdown = MagicMock(return_value=None)
        self.generate_reply = AsyncMock(return_value=None)
        self.start = AsyncMock(return_value=None)
        self.input = SimpleNamespace(audio=None)
        self.output = SimpleNamespace(audio=None)


def _make_ctx(
    *,
    job_id: str = "AJ_1",
    room: _FakeRoom | None = None,
    metadata: dict[str, object] | None = None,
    primary_session: object | None = None,
) -> MagicMock:
    fake_room = room or _FakeRoom()
    ctx = MagicMock()
    ctx.job = SimpleNamespace(
        id=job_id,
        room=SimpleNamespace(name=fake_room.name),
        metadata=json.dumps(metadata) if metadata is not None else "",
    )
    ctx.room = fake_room
    ctx.connect = AsyncMock(return_value=None)
    ctx.wait_for_participant = AsyncMock(return_value=SimpleNamespace(identity="cand-1"))
    ctx.delete_room = AsyncMock(return_value=None)
    ctx.shutdown = MagicMock(return_value=None)
    ctx.make_session_report = MagicMock(
        return_value=SimpleNamespace(
            audio_recording_path=None,
            audio_recording_started_at=None,
            timestamp=100.0,
            duration=10.0,
        )
    )
    if primary_session is None:
        type(ctx).primary_session = property(
            lambda _self: (_ for _ in ()).throw(RuntimeError("no primary session"))
        )
    else:
        type(ctx).primary_session = property(lambda _self: primary_session)
    return ctx


# ---------------------------------------------------------------------------
# ReconnectGraceController tests
# ---------------------------------------------------------------------------


async def test_reconnect_grace_timer_starts_before_interrupt_and_recovers_on_rejoin(
    sample_brief: InterviewBrief,
    make_clock,
) -> None:
    clock = make_clock(1_000.0)
    state = InterviewState(brief=sample_brief, interview_id="iv-1", clock=clock)
    state.start_technical()
    clock.advance(40.0)

    cand = SimpleNamespace(
        identity="cand-1", disconnect_reason=rtc.DisconnectReason.CLIENT_INITIATED
    )
    room = _FakeRoom(remote_participants={"cand-1": cand})
    session = _FakeSession(state)

    controller = ReconnectGraceController(
        room=room,
        session=session,
        state=state,
        candidate_identity="cand-1",
        grace_seconds=0.08,
        max_duration_seconds=30.0,
    )

    # Assert grace_task is ALREADY scheduled before session.interrupt(force=True) runs.
    saw_timer_before_interrupt = False

    def _interrupt_side_effect(*, force: bool = False) -> None:
        nonlocal saw_timer_before_interrupt
        assert force is True
        saw_timer_before_interrupt = (
            controller.grace_task is not None and not controller.grace_task.done()
        )
        raise RuntimeError("no active speech handle")

    session.interrupt.side_effect = _interrupt_side_effect

    controller.attach()
    # Dormant before activate(): disconnect events must not arm grace prematurely.
    room.emit("participant_disconnected", cand)
    assert controller.grace_task is None

    controller.activate()

    room.emit("participant_disconnected", cand)
    assert saw_timer_before_interrupt is True
    assert controller.grace_task is not None and not controller.grace_task.done()
    session.interrupt.assert_called_once_with(force=True)

    # Topic timer stays paused during disconnect — even if advance_topic runs mid-disconnect.
    clock.advance(50.0)
    assert state.topic_elapsed_seconds == 40.0
    state.advance_topic("Finished topic 1 right as candidate dropped.")
    clock.advance(25.0)
    assert state.topic_elapsed_seconds == 0.0

    # Candidate reconnects within grace -> timer cancelled, topic timer resumed, welcome-back sent.
    room.emit("participant_connected", SimpleNamespace(identity="cand-1"))
    await asyncio.sleep(0.02)
    assert controller.grace_task is None
    assert controller.closing is False
    session.shutdown.assert_not_called()
    session.generate_reply.assert_awaited_once()

    clock.advance(15.0)
    assert state.topic_elapsed_seconds == 15.0
    controller.cancel_timers()


async def test_reconnect_grace_expires_and_shuts_down_session(
    sample_brief: InterviewBrief,
) -> None:
    state = InterviewState(brief=sample_brief, interview_id="iv-1")
    cand = SimpleNamespace(
        identity="cand-1", disconnect_reason=rtc.DisconnectReason.CLIENT_INITIATED
    )
    room = _FakeRoom(remote_participants={"cand-1": cand})
    session = _FakeSession(state)

    controller = ReconnectGraceController(
        room=room,
        session=session,
        state=state,
        candidate_identity="cand-1",
        grace_seconds=0.03,
        max_duration_seconds=30.0,
    )
    controller.attach()
    controller.activate()

    room.emit("participant_disconnected", cand)
    await asyncio.sleep(0.06)

    assert controller.closing is True
    session.shutdown.assert_called_once_with(drain=False)


async def test_reconnect_welcome_back_failure_is_caught_safely(
    sample_brief: InterviewBrief,
) -> None:
    state = InterviewState(brief=sample_brief, interview_id="iv-1")
    cand = SimpleNamespace(
        identity="cand-1", disconnect_reason=rtc.DisconnectReason.CLIENT_INITIATED
    )
    room = _FakeRoom(remote_participants={"cand-1": cand})
    session = _FakeSession(state)
    session.generate_reply.side_effect = RuntimeError("session draining goodbye")

    controller = ReconnectGraceController(
        room=room,
        session=session,
        state=state,
        candidate_identity="cand-1",
        grace_seconds=0.2,
        max_duration_seconds=30.0,
    )
    controller.attach()
    controller.activate()

    room.emit("participant_disconnected", cand)
    room.emit("participant_connected", SimpleNamespace(identity="cand-1"))
    await asyncio.sleep(0.02)
    assert controller.closing is False
    controller.cancel_timers()


async def test_reconnect_immediate_absence_room_deleted_and_max_duration(
    sample_brief: InterviewBrief,
) -> None:
    state = InterviewState(brief=sample_brief, interview_id="iv-1")

    # 1. Candidate absent immediately upon activate() starts grace timer right away.
    room_empty = _FakeRoom(remote_participants={})
    session_1 = _FakeSession(state)
    c1 = ReconnectGraceController(
        room=room_empty,
        session=session_1,
        state=state,
        candidate_identity="cand-1",
        grace_seconds=0.03,
        max_duration_seconds=30.0,
    )
    c1.attach()
    c1.activate()
    assert c1.grace_task is not None
    await asyncio.sleep(0.06)
    session_1.shutdown.assert_called_once_with(drain=False)

    # 2. ROOM_DELETED shuts down immediately without waiting for grace timer.
    cand_deleted = SimpleNamespace(
        identity="cand-1", disconnect_reason=rtc.DisconnectReason.ROOM_DELETED
    )
    room_2 = _FakeRoom(remote_participants={"cand-1": cand_deleted})
    session_2 = _FakeSession(state)
    c2 = ReconnectGraceController(
        room=room_2,
        session=session_2,
        state=state,
        candidate_identity="cand-1",
        grace_seconds=60.0,
        max_duration_seconds=30.0,
    )
    c2.attach()
    c2.activate()
    room_2.emit("participant_disconnected", cand_deleted)
    assert c2.closing is True
    assert c2.grace_task is None
    session_2.shutdown.assert_called_once_with(drain=False)

    # 3. Hard max-call-duration cap closes session cleanly.
    room_3 = _FakeRoom(remote_participants={"cand-1": SimpleNamespace(identity="cand-1")})
    session_3 = _FakeSession(state)
    c3 = ReconnectGraceController(
        room=room_3,
        session=session_3,
        state=state,
        candidate_identity="cand-1",
        grace_seconds=60.0,
        max_duration_seconds=0.03,
    )
    c3.attach()
    c3.activate()
    await asyncio.sleep(0.06)
    assert c3.closing is True
    session_3.shutdown.assert_called_once_with(drain=False)

    # 4. Room already disconnected on activate() shuts down immediately.
    room_4 = _FakeRoom(connected=False, remote_participants={})
    session_4 = _FakeSession(state)
    c4 = ReconnectGraceController(
        room=room_4,
        session=session_4,
        state=state,
        candidate_identity="cand-1",
        grace_seconds=60.0,
        max_duration_seconds=30.0,
    )
    c4.attach()
    c4.activate()
    assert c4.closing is True
    assert c4.grace_task is None
    session_4.shutdown.assert_called_once_with(drain=False)

    # 5. Live room "disconnected" event cancels pending grace timer and shuts down immediately.
    cand_5 = SimpleNamespace(
        identity="cand-1", disconnect_reason=rtc.DisconnectReason.CLIENT_INITIATED
    )
    room_5 = _FakeRoom(remote_participants={"cand-1": cand_5})
    session_5 = _FakeSession(state)
    c5 = ReconnectGraceController(
        room=room_5,
        session=session_5,
        state=state,
        candidate_identity="cand-1",
        grace_seconds=60.0,
        max_duration_seconds=30.0,
    )
    c5.attach()
    c5.activate()
    room_5.emit("participant_disconnected", cand_5)
    assert c5.grace_task is not None
    room_5.emit("disconnected", "server_shutdown")
    assert c5.closing is True
    assert c5.grace_task is None
    session_5.shutdown.assert_called_once_with(drain=False)


# ---------------------------------------------------------------------------
# Web interview lifecycle & ownership error handling in server.py
# ---------------------------------------------------------------------------


def _patch_server_deps(
    monkeypatch: pytest.MonkeyPatch,
    *,
    api_client: MagicMock,
    session_factory,
) -> None:
    monkeypatch.setattr(
        server_mod,
        "get_settings",
        lambda: AgentSettings(
            _env_file=None,
            sarvam_api_key="test-key",
            api_base_url="http://api.test",
            internal_api_secret="sec-123",
            reconnect_grace_seconds=60,
        ),
    )
    monkeypatch.setattr(server_mod, "_build_api_client", lambda _settings: api_client)
    monkeypatch.setattr(server_mod, "build_voice_session", session_factory)


async def test_web_session_not_owner_never_deletes_room_or_posts_ended(
    monkeypatch: pytest.MonkeyPatch,
    sample_brief: InterviewBrief,
) -> None:
    api_client = MagicMock()
    api_client.fetch_interview_context = AsyncMock(side_effect=NotOwnerError("stale job"))
    api_client.notify_interview_ended = AsyncMock(return_value=True)

    _patch_server_deps(monkeypatch, api_client=api_client, session_factory=MagicMock())
    ctx = _make_ctx(
        job_id="AJ_stale",
        metadata={"interview_id": "iv-1", "candidate_user_id": "cand-1"},
    )

    await server_mod.interview_session(ctx)
    ctx.delete_room.assert_not_awaited()
    api_client.notify_interview_ended.assert_not_awaited()
    ctx.shutdown.assert_called_once()

    # Also verify NOT_OWNER / ALREADY_COMPLETED on /started never deletes room or posts /ended.
    api_client_2 = MagicMock()
    api_client_2.fetch_interview_context = AsyncMock(return_value=sample_brief)
    api_client_2.mark_interview_started = AsyncMock(
        side_effect=InterviewAlreadyCompletedError("already done")
    )
    api_client_2.notify_interview_ended = AsyncMock(return_value=True)

    tts_mock = MagicMock()
    _patch_server_deps(
        monkeypatch,
        api_client=api_client_2,
        session_factory=lambda _s, st: (_FakeSession(st), tts_mock),
    )
    ctx2 = _make_ctx(
        job_id="AJ_dup",
        metadata={"interview_id": "iv-1", "candidate_user_id": "cand-1"},
    )

    await server_mod.interview_session(ctx2)
    ctx2.delete_room.assert_not_awaited()
    api_client_2.notify_interview_ended.assert_not_awaited()
    ctx2.shutdown.assert_called_once()


async def test_web_session_agent_restarted_on_context_closes_cleanly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api_client = MagicMock()
    api_client.fetch_interview_context = AsyncMock(side_effect=AgentRestartedError("crashed"))
    api_client.notify_interview_ended = AsyncMock(return_value=True)

    _patch_server_deps(monkeypatch, api_client=api_client, session_factory=MagicMock())
    ctx = _make_ctx(
        job_id="AJ_restarted",
        metadata={"interview_id": "iv-99", "candidate_user_id": "cand-1"},
    )

    await server_mod.interview_session(ctx)
    api_client.notify_interview_ended.assert_awaited_once()
    assert api_client.notify_interview_ended.call_args.kwargs["reason"] == "agent_restart_rejected"
    ctx.delete_room.assert_awaited_once()
    ctx.shutdown.assert_called_once_with(reason="agent_restart_rejected")


async def test_web_session_prebuild_failure_leaves_interview_ready_without_calling_started(
    monkeypatch: pytest.MonkeyPatch,
    sample_brief: InterviewBrief,
) -> None:
    api_client = MagicMock()
    api_client.fetch_interview_context = AsyncMock(return_value=sample_brief)
    api_client.mark_interview_started = AsyncMock()
    api_client.notify_interview_ended = AsyncMock(return_value=True)

    def _boom(_settings, _state):
        raise RuntimeError("SARVAM_API_KEY missing")

    _patch_server_deps(monkeypatch, api_client=api_client, session_factory=_boom)
    ctx = _make_ctx(
        job_id="AJ_badcfg",
        metadata={"interview_id": "iv-2", "candidate_user_id": "cand-1"},
    )

    await server_mod.interview_session(ctx)
    api_client.mark_interview_started.assert_not_awaited()
    api_client.notify_interview_ended.assert_not_awaited()
    ctx.delete_room.assert_awaited_once()
    ctx.shutdown.assert_called_once_with(reason="session_build_failed")


async def test_web_session_post_started_exception_still_posts_ended_and_deletes_room(
    monkeypatch: pytest.MonkeyPatch,
    sample_brief: InterviewBrief,
) -> None:
    api_client = MagicMock()
    api_client.fetch_interview_context = AsyncMock(return_value=sample_brief)
    api_client.mark_interview_started = AsyncMock(return_value={"status": "in_progress"})
    api_client.notify_interview_ended = AsyncMock(return_value=True)
    api_client.complete_interview = AsyncMock(return_value=True)

    created_sessions: list[_FakeSession] = []

    def _factory(_settings, st):
        sess = _FakeSession(st)
        sess.start = AsyncMock(side_effect=RuntimeError("boom inside session.start"))
        created_sessions.append(sess)
        return sess, MagicMock()

    _patch_server_deps(monkeypatch, api_client=api_client, session_factory=_factory)
    room = _FakeRoom(remote_participants={"cand-1": SimpleNamespace(identity="cand-1")})
    ctx = _make_ctx(
        job_id="AJ_boom",
        room=room,
        metadata={"interview_id": "iv-3", "candidate_user_id": "cand-1"},
    )

    with pytest.raises(RuntimeError, match="boom inside session.start"):
        await server_mod.interview_session(ctx)

    # Must have called /ended and delete_room even though primary_session was never set.
    api_client.notify_interview_ended.assert_awaited_once()
    ctx.delete_room.assert_awaited_once()

    # Running on_session_end afterwards must not double-post /ended.
    await server_mod.on_session_end(ctx)
    api_client.notify_interview_ended.assert_awaited_once()


async def test_web_session_happy_path_disables_session_host_and_posts_ended_before_mp3_export(
    monkeypatch: pytest.MonkeyPatch,
    sample_brief: InterviewBrief,
) -> None:
    call_order: list[str] = []

    api_client = MagicMock()
    api_client.fetch_interview_context = AsyncMock(return_value=sample_brief)
    api_client.mark_interview_started = AsyncMock(return_value={"status": "in_progress"})

    async def _record_ended(*_args, **_kwargs):
        call_order.append("notify_ended")
        return True

    async def _record_complete(*_args, **_kwargs):
        call_order.append("complete_interview")
        return True

    api_client.notify_interview_ended = AsyncMock(side_effect=_record_ended)
    api_client.upload_interview_recording = AsyncMock(return_value=True)
    api_client.complete_interview = AsyncMock(side_effect=_record_complete)

    created: list[_FakeSession] = []

    def _factory(_settings, st):
        sess = _FakeSession(st)
        created.append(sess)
        return sess, MagicMock()

    def _fake_export(**_kwargs):
        call_order.append("export_recording")
        return SimpleNamespace(
            export_json_path=Path("/tmp/export.json"),
            audio_file_path=None,
            payload={"turns": [], "duration_sec": 12.0},
        )

    _patch_server_deps(monkeypatch, api_client=api_client, session_factory=_factory)
    monkeypatch.setattr(server_mod, "export_session_recording", _fake_export)

    room = _FakeRoom(remote_participants={"cand-1": SimpleNamespace(identity="cand-1")})
    ctx = _make_ctx(
        job_id="AJ_happy",
        room=room,
        metadata={"interview_id": "iv-4", "candidate_user_id": "cand-1"},
    )

    await server_mod.interview_session(ctx)
    sess = created[0]
    ctx.wait_for_participant.assert_awaited_once_with(identity="cand-1")
    sess.start.assert_awaited_once()
    start_kwargs = sess.start.call_args.kwargs
    assert start_kwargs["session_host"] is False
    assert start_kwargs["record"] is False
    assert start_kwargs["room_options"].close_on_disconnect is False
    assert start_kwargs["room_options"].delete_room_on_close is True
    assert start_kwargs["room_options"].participant_identity == "cand-1"
    assert start_kwargs["room_options"].text_input is False

    # Verify controller.activate() ran: disconnecting the room shuts down the active session.
    room.emit("disconnected", "room_closed")
    sess.shutdown.assert_called_once_with(drain=False)

    # Simulate LiveKit calling on_session_end with primary_session present.
    type(ctx).primary_session = property(lambda _self: sess)
    await server_mod.on_session_end(ctx)
    assert call_order == ["notify_ended", "export_recording", "complete_interview"]


async def test_web_session_candidate_timeout_started_restart_and_ended_retry(
    monkeypatch: pytest.MonkeyPatch,
    sample_brief: InterviewBrief,
) -> None:
    # 1. Candidate fails to join -> deletes room, shuts down, never calls /started or /ended.
    api_1 = MagicMock()
    api_1.fetch_interview_context = AsyncMock(return_value=sample_brief)
    api_1.mark_interview_started = AsyncMock()
    api_1.notify_interview_ended = AsyncMock(return_value=True)
    _patch_server_deps(
        monkeypatch,
        api_client=api_1,
        session_factory=lambda _s, st: (_FakeSession(st), MagicMock()),
    )
    ctx_1 = _make_ctx(
        job_id="AJ_timeout",
        metadata={"interview_id": "iv-t1", "candidate_user_id": "cand-1"},
    )
    ctx_1.wait_for_participant = AsyncMock(side_effect=TimeoutError("no candidate"))

    await server_mod.interview_session(ctx_1)
    api_1.mark_interview_started.assert_not_awaited()
    api_1.notify_interview_ended.assert_not_awaited()
    ctx_1.delete_room.assert_awaited_once()
    ctx_1.shutdown.assert_called_once_with(reason="candidate_never_joined")

    # 2. /started returns AGENT_RESTARTED -> posts /ended, deletes room, shuts down.
    api_2 = MagicMock()
    api_2.fetch_interview_context = AsyncMock(return_value=sample_brief)
    api_2.mark_interview_started = AsyncMock(side_effect=AgentRestartedError("restarted"))
    api_2.notify_interview_ended = AsyncMock(return_value=True)
    _patch_server_deps(
        monkeypatch,
        api_client=api_2,
        session_factory=lambda _s, st: (_FakeSession(st), MagicMock()),
    )
    ctx_2 = _make_ctx(
        job_id="AJ_restart_started",
        metadata={"interview_id": "iv-t2", "candidate_user_id": "cand-1"},
    )

    await server_mod.interview_session(ctx_2)
    api_2.notify_interview_ended.assert_awaited_once()
    assert api_2.notify_interview_ended.call_args.kwargs["reason"] == "agent_restart_rejected"
    ctx_2.delete_room.assert_awaited_once()
    ctx_2.shutdown.assert_called_once_with(reason="agent_restart_rejected")

    # 3. If initial /ended fails (returns False), on_session_end retries it.
    api_3 = MagicMock()
    api_3.fetch_interview_context = AsyncMock(return_value=sample_brief)
    api_3.mark_interview_started = AsyncMock(return_value={"status": "in_progress"})
    api_3.notify_interview_ended = AsyncMock(side_effect=[False, True])
    api_3.complete_interview = AsyncMock(return_value=True)

    def _boom_factory(_s, st):
        sess = _FakeSession(st)
        sess.start = AsyncMock(side_effect=RuntimeError("boom"))
        return sess, MagicMock()

    _patch_server_deps(monkeypatch, api_client=api_3, session_factory=_boom_factory)
    room_3 = _FakeRoom(remote_participants={"cand-1": SimpleNamespace(identity="cand-1")})
    ctx_3 = _make_ctx(
        job_id="AJ_retry_ended",
        room=room_3,
        metadata={"interview_id": "iv-t3", "candidate_user_id": "cand-1"},
    )

    with pytest.raises(RuntimeError, match="boom"):
        await server_mod.interview_session(ctx_3)
    assert api_3.notify_interview_ended.await_count == 1

    await server_mod.on_session_end(ctx_3)
    assert api_3.notify_interview_ended.await_count == 2


async def test_web_session_started_non_409_error_deletes_room_without_posting_ended(
    monkeypatch: pytest.MonkeyPatch,
    sample_brief: InterviewBrief,
) -> None:
    api_client = MagicMock()
    api_client.fetch_interview_context = AsyncMock(return_value=sample_brief)
    api_client.mark_interview_started = AsyncMock(side_effect=InternalApiError("503 down"))
    api_client.notify_interview_ended = AsyncMock(return_value=True)

    _patch_server_deps(
        monkeypatch,
        api_client=api_client,
        session_factory=lambda _s, st: (_FakeSession(st), MagicMock()),
    )
    ctx = _make_ctx(
        job_id="AJ_503",
        metadata={"interview_id": "iv-5", "candidate_user_id": "cand-1"},
    )

    await server_mod.interview_session(ctx)
    api_client.notify_interview_ended.assert_not_awaited()
    ctx.delete_room.assert_awaited_once()
    ctx.shutdown.assert_called_once_with(reason="started_handshake_failed")


async def test_web_session_posts_complete_before_audio_upload_and_deletes_run_dir_even_on_failure(
    monkeypatch: pytest.MonkeyPatch,
    sample_brief: InterviewBrief,
    tmp_path: Path,
) -> None:
    call_order: list[str] = []
    run_dir = tmp_path / "web_20261227_AJ_order"
    run_dir.mkdir(parents=True)
    export_json = run_dir / "session_export.json"
    audio_file = run_dir / "recording.mp3"
    export_json.write_text('{"candidate_name": "PII"}', encoding="utf-8")
    audio_file.write_bytes(b"ID3audio")

    api_client = MagicMock()
    api_client.fetch_interview_context = AsyncMock(return_value=sample_brief)
    api_client.mark_interview_started = AsyncMock(return_value={"status": "in_progress"})
    api_client.notify_interview_ended = AsyncMock(return_value=True)
    api_client.complete_interview = AsyncMock(return_value=True)

    async def _complete(*_args, **_kwargs):
        call_order.append("complete")
        return True

    async def _upload(*_args, **_kwargs):
        call_order.append("upload")
        return False  # Even on failed upload, PII files on disk must be removed.

    api_client.complete_interview = AsyncMock(side_effect=_complete)
    api_client.upload_interview_recording = AsyncMock(side_effect=_upload)

    created: list[_FakeSession] = []
    _patch_server_deps(
        monkeypatch,
        api_client=api_client,
        session_factory=lambda _s, st: (
            created.append(_FakeSession(st)) or created[-1],
            MagicMock(),
        ),
    )
    monkeypatch.setattr(
        server_mod,
        "export_session_recording",
        lambda **_kwargs: SimpleNamespace(
            export_json_path=export_json,
            audio_file_path=audio_file,
            payload={"turns": [], "duration_sec": 30.0},
        ),
    )

    room = _FakeRoom(remote_participants={"cand-1": SimpleNamespace(identity="cand-1")})
    ctx = _make_ctx(
        job_id="AJ_order",
        room=room,
        metadata={"interview_id": "iv-order", "candidate_user_id": "cand-1"},
    )
    await server_mod.interview_session(ctx)
    type(ctx).primary_session = property(lambda _self: created[0])

    await server_mod.on_session_end(ctx)
    assert call_order == ["complete", "upload"]
    assert not run_dir.exists()


async def test_web_session_export_exception_still_attempts_complete_and_sweeps_stale_runs(
    monkeypatch: pytest.MonkeyPatch,
    sample_brief: InterviewBrief,
    tmp_path: Path,
) -> None:
    import os

    stale_web_dir = tmp_path / "web_old_run"
    stale_web_dir.mkdir()
    (stale_web_dir / "session_export.json").write_text("{}", encoding="utf-8")
    old_mtime = 1_000_000.0
    os.utime(stale_web_dir, (old_mtime, old_mtime))

    standalone_dir = tmp_path / "20261227_local_console"
    standalone_dir.mkdir()
    os.utime(standalone_dir, (old_mtime, old_mtime))

    api_client = MagicMock()
    api_client.fetch_interview_context = AsyncMock(return_value=sample_brief)
    api_client.mark_interview_started = AsyncMock(return_value={"status": "in_progress"})
    api_client.notify_interview_ended = AsyncMock(return_value=True)
    api_client.complete_interview = AsyncMock(return_value=True)
    api_client.complete_interview = AsyncMock(return_value=True)
    api_client.upload_interview_recording = AsyncMock(return_value=True)

    created: list[_FakeSession] = []
    monkeypatch.setattr(
        server_mod,
        "get_settings",
        lambda: AgentSettings(
            _env_file=None,
            sarvam_api_key="test-key",
            api_base_url="http://api.test",
            internal_api_secret="sec-123",
            runs_dir=str(tmp_path),
        ),
    )
    monkeypatch.setattr(server_mod, "_build_api_client", lambda _settings: api_client)
    monkeypatch.setattr(
        server_mod,
        "build_voice_session",
        lambda _s, st: (created.append(_FakeSession(st)) or created[-1], MagicMock()),
    )

    def _boom_export(**_kwargs):
        raise RuntimeError("disk full during transcode")

    monkeypatch.setattr(server_mod, "export_session_recording", _boom_export)

    room = _FakeRoom(remote_participants={"cand-1": SimpleNamespace(identity="cand-1")})
    ctx = _make_ctx(
        job_id="AJ_export_err",
        room=room,
        metadata={"interview_id": "iv-export-err", "candidate_user_id": "cand-1"},
    )
    await server_mod.interview_session(ctx)
    type(ctx).primary_session = property(lambda _self: created[0])

    await server_mod.on_session_end(ctx)
    # Even though export failed, /complete was still called with fallback payload!
    api_client.complete_interview.assert_awaited_once()
    assert not stale_web_dir.exists()
    assert standalone_dir.exists()
