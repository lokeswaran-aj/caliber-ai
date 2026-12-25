from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from livekit.agents import AgentSession, ChatContext, ChatMessage
from livekit.plugins import sarvam

from caliber_agent.agents import IntroAgent, TechnicalInterviewerAgent, WrapUpAgent
from caliber_agent.config import get_settings
from caliber_agent.fixtures import InterviewBrief, InterviewTopic, MemoryProbe
from caliber_agent.prompts import (
    build_intro_instructions,
    build_technical_instructions,
    build_wrap_up_instructions,
)
from caliber_agent.state import InterviewState


def _two_topic_brief() -> InterviewBrief:
    return InterviewBrief(
        brief_id="workflow-test-brief",
        candidate_name="Sam",
        role_title="Full-Stack + AI Engineer",
        company_context="Voice AI startup scaling real-time agents.",
        candidate_summary=(
            "Built LiveKit voice agents with FastAPI, PostgreSQL, and Redis; "
            "built a UPI payments webhook service."
        ),
        target_duration_min=10,
        keyterms=["LiveKit", "FastAPI", "PostgreSQL", "Redis", "idempotency"],
        topics=[
            InterviewTopic(
                id="topic-voice-scale",
                category="resume_deep_dive",
                title="Voice Worker Isolation",
                opening_question=(
                    "How did you stop slow database writes from adding latency to live voice calls?"
                ),
                key_concepts_to_probe=[
                    "decoupling live audio loop from DB persistence via Redis queue",
                    "PostgreSQL connection pooling under burst traffic",
                ],
                nudge_hints=[
                    "What happens to turn latency if Postgres takes two seconds mid-call?",
                    "Think about pushing persistence to an async Redis worker queue.",
                ],
                target_minutes=4,
            ),
            InterviewTopic(
                id="topic-memory-idempotency",
                category="memory_probe",
                title="Webhook Idempotency",
                opening_question=(
                    "Last time webhook retries tripped you up. If two identical payment webhooks "
                    "arrive at the same millisecond, how do you ensure you only credit once?"
                ),
                key_concepts_to_probe=[
                    "PostgreSQL UNIQUE constraint on idempotency key",
                    "atomic conditional state update instead of check-then-insert",
                ],
                nudge_hints=[
                    "What happens if two workers both run SELECT first and see no row?",
                    "Think about INSERT ON CONFLICT DO NOTHING with a Postgres UNIQUE constraint.",
                ],
                target_minutes=3,
            ),
        ],
        past_mistakes=[
            MemoryProbe(
                topic="Webhook Idempotency",
                past_mistake=(
                    "Only checked Redis cache without a durable Postgres UNIQUE constraint."
                ),
                expected_mastery=(
                    "Enforces idempotency atomically with a Postgres UNIQUE constraint and "
                    "guarded state transition."
                ),
            )
        ],
    )


def _live_sarvam_llm() -> sarvam.LLM:
    settings = get_settings()
    if not settings.sarvam_api_key:
        pytest.skip("SARVAM_API_KEY not configured in .env")
    return sarvam.LLM(
        model="sarvam-105b-conversations",
        api_key=settings.sarvam_api_key,
    )


# ---------------------------------------------------------------------------
# Fast deterministic prompt-builder unit tests (no network)
# ---------------------------------------------------------------------------


def test_intro_prompt_includes_role_candidate_and_voice_rules() -> None:
    state = InterviewState(brief=_two_topic_brief())

    prompt = build_intro_instructions(state)

    assert "Sam" in prompt
    assert "Full-Stack + AI Engineer" in prompt
    assert "start_technical_round" in prompt
    assert "markdown" in prompt.lower()


def test_technical_prompt_scopes_to_active_topic_and_includes_memory_probe() -> None:
    state = InterviewState(brief=_two_topic_brief())
    state.start_technical()

    topic1_prompt = build_technical_instructions(state)
    assert "Topic 1 of 2" in topic1_prompt
    assert "Voice Worker Isolation" in topic1_prompt
    assert "Webhook Idempotency" not in topic1_prompt
    assert "advance_topic" in topic1_prompt

    state.advance_topic("Covered Redis worker decoupling and connection pooling.")
    topic2_prompt = build_technical_instructions(state)
    assert "Topic 2 of 2" in topic2_prompt
    assert "Webhook Idempotency" in topic2_prompt
    assert "Voice Worker Isolation" not in topic2_prompt
    assert "Only checked Redis cache" in topic2_prompt


def test_wrap_up_prompt_summarizes_completed_topics() -> None:
    state = InterviewState(brief=_two_topic_brief())
    state.start_technical()
    state.advance_topic("Strong explanation of Redis worker decoupling.")
    state.advance_topic("Fixed past mistake with Postgres UNIQUE constraint.")

    prompt = build_wrap_up_instructions(state)

    assert "Sam" in prompt
    assert "Voice Worker Isolation" in prompt
    assert "Webhook Idempotency" in prompt
    assert "end_interview" in prompt
    assert "numeric score" in prompt.lower()


def test_technical_prompt_does_not_leak_unmatched_memory_probe() -> None:
    brief = _two_topic_brief()
    brief.topics[1].title = "Completely Different Topic"
    state = InterviewState(brief=brief)
    state.start_technical()
    state.advance_topic("Finished topic 1.")

    prompt = build_technical_instructions(state)
    assert "Only checked Redis cache" not in prompt


@pytest.mark.asyncio
async def test_technical_on_user_turn_completed_injects_over_budget_notice_once() -> None:
    now = [1_000.0]
    state = InterviewState(brief=_two_topic_brief(), clock=lambda: now[0])
    state.start_technical()
    agent = TechnicalInterviewerAgent(state=state)
    msg = ChatMessage(role="user", content=["We used Redis."])

    # Before reaching 4-minute target: no pacing notice injected
    now[0] += 120.0
    turn_ctx_early = ChatContext()
    await agent.on_user_turn_completed(turn_ctx_early, msg)
    assert turn_ctx_early.items == []

    # Crosses 4-minute target: injects one system pacing notice
    now[0] += 130.0
    turn_ctx_over = ChatContext()
    await agent.on_user_turn_completed(turn_ctx_over, msg)
    assert len(turn_ctx_over.items) == 1
    injected = turn_ctx_over.items[0]
    assert isinstance(injected, ChatMessage)
    assert injected.role == "system"
    assert "advance_topic" in (injected.text_content or "")

    # Subsequent turn on the same topic does not duplicate the notice
    now[0] += 30.0
    turn_ctx_repeat = ChatContext()
    await agent.on_user_turn_completed(turn_ctx_repeat, msg)
    assert turn_ctx_repeat.items == []


@pytest.mark.asyncio
async def test_advance_topic_guards_parallel_calls_in_same_speech_handle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = InterviewState(brief=_two_topic_brief())
    state.start_technical()
    agent = TechnicalInterviewerAgent(state=state)

    updated_instructions: list[str] = []

    async def _fake_update_instructions(instructions: str) -> None:
        updated_instructions.append(instructions)

    monkeypatch.setattr(agent, "update_instructions", _fake_update_instructions)

    same_handle = object()
    ctx = SimpleNamespace(userdata=state, speech_handle=same_handle)

    first = await agent.advance_topic(ctx, "Covered topic 1.")  # type: ignore[arg-type]
    assert isinstance(first, str) and "topic 2 of 2" in first
    assert state.current_topic_number == 2
    assert len(updated_instructions) == 1

    # Second parallel call on the same speech_handle must not skip topic 2
    second = await agent.advance_topic(ctx, "Accidental duplicate.")  # type: ignore[arg-type]
    assert isinstance(second, str) and "already advanced" in second.lower()
    assert state.phase == "technical"
    assert state.current_topic_number == 2

    # Next turn (new speech_handle) advances cleanly to WrapUpAgent
    next_ctx = SimpleNamespace(userdata=state, speech_handle=object())
    final = await agent.advance_topic(next_ctx, "Covered topic 2.")  # type: ignore[arg-type]
    assert isinstance(final, WrapUpAgent)
    assert state.phase == "wrap_up"


@pytest.mark.asyncio
async def test_intro_agent_runs_on_ready_before_greeting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    state = InterviewState(brief=_two_topic_brief())
    order: list[str] = []

    async def _on_ready() -> None:
        order.append("on_ready")

    class _FakeSession:
        async def generate_reply(self, *, instructions: str) -> None:
            assert instructions
            order.append("generate_reply")

    agent = IntroAgent(state=state, on_ready=_on_ready)
    monkeypatch.setattr(IntroAgent, "session", property(lambda _self: _FakeSession()))

    await agent.on_enter()
    assert order == ["on_ready", "generate_reply"]


# ---------------------------------------------------------------------------
# LiveKit AgentSession workflow tests against real sarvam-105b-conversations
# ---------------------------------------------------------------------------


@pytest.mark.live
@pytest.mark.asyncio
async def test_intro_hands_off_to_technical_when_candidate_is_ready() -> None:
    state = InterviewState(brief=_two_topic_brief())
    async with (
        _live_sarvam_llm() as llm,
        AgentSession[InterviewState](llm=llm, userdata=state) as session,
    ):
        intro_greeting = await session.start(IntroAgent(state=state), capture_run=True)
        assert intro_greeting is not None
        intro_greeting.expect.next_event().is_agent_handoff(new_agent_type=IntroAgent)
        intro_greeting.expect.next_event().is_message(role="assistant")
        intro_greeting.expect.no_more_events()

        result = await session.run(user_input="Hi! Yeah, sounds good, I'm ready to get started.")

        result.expect.contains_function_call(name="start_technical_round")
        result.expect.contains_agent_handoff(new_agent_type=TechnicalInterviewerAgent)
        msg = result.expect.contains_message(role="assistant")
        await msg.judge(
            llm,
            intent=(
                "Transitions into the technical interview and asks an opening technical "
                "question about preventing slow database writes from adding latency to "
                "live voice calls."
            ),
        )
        assert state.phase == "technical"
        assert state.current_topic_number == 1


@pytest.mark.live
@pytest.mark.asyncio
async def test_technical_nudges_vague_answer_instead_of_advancing() -> None:
    state = InterviewState(brief=_two_topic_brief())
    state.start_technical()

    async with (
        _live_sarvam_llm() as llm,
        AgentSession[InterviewState](llm=llm, userdata=state) as session,
    ):
        agent = TechnicalInterviewerAgent(state=state)
        await session.start(agent, capture_run=True)

        result = await session.run(
            user_input=(
                "Honestly we just put it on the cloud with Redis and Postgres and it scaled fine."
            )
        )

        # Must stay on topic 1 and probe deeper rather than skipping ahead
        assert state.phase == "technical"
        assert state.current_topic_number == 1
        msg = result.expect.next_event().is_message(role="assistant")
        await msg.judge(
            llm,
            intent=(
                "Politely pushes the candidate to be more concrete by asking a focused "
                "follow-up question about how slow database queries affect live call or turn "
                "latency or how voice workers are isolated from DB writes, without giving away "
                "the complete solution."
            ),
        )
        result.expect.no_more_events()


@pytest.mark.live
@pytest.mark.asyncio
async def test_technical_advances_topics_and_hands_off_to_wrap_up() -> None:
    state = InterviewState(brief=_two_topic_brief())
    state.start_technical()

    async with (
        _live_sarvam_llm() as llm,
        AgentSession[InterviewState](llm=llm, userdata=state) as session,
    ):
        agent = TechnicalInterviewerAgent(state=state)
        await session.start(agent, capture_run=True)

        # Seed a realistic prior follow-up exchange on Topic 1 so the model has seen
        # thorough probing and is ready to advance cleanly to Topic 2.
        seeded = ChatContext()
        seeded.add_message(
            role="assistant",
            content=(
                "How did you stop slow database writes from adding latency to live voice calls?"
            ),
        )
        seeded.add_message(
            role="user",
            content=(
                "We kept the LiveKit voice loop completely decoupled from Postgres writes by "
                "pushing session events to a Redis queue consumed by separate async workers."
            ),
        )
        seeded.add_message(
            role="assistant",
            content=(
                "Got it. And how did you prevent connection pool exhaustion during traffic spikes?"
            ),
        )
        await agent.update_chat_ctx(seeded)

        turn1 = await session.run(
            user_input=(
                "We put PgBouncer in transaction pooling mode in front of Postgres, capped "
                "per-worker concurrency, and added backpressure with dead-letter queues in Redis "
                "so spikes never touch live voice latency. Happy to move to the next topic if "
                "that covers it."
            )
        )
        turn1.expect.contains_function_call(name="advance_topic")
        turn1.expect.contains_message(role="assistant")
        assert state.phase == "technical"
        assert state.current_topic_number == 2
        assert "Webhook Idempotency" in (session.current_agent.instructions or "")

        # Seed a follow-up exchange on Topic 2 (the final topic) and complete it -> WrapUpAgent
        seeded2 = session.current_agent.chat_ctx.copy(exclude_instructions=True)
        seeded2.add_message(
            role="user",
            content=(
                "Two concurrent workers running SELECT first can both miss each other and "
                "double-credit. So I enforce a Postgres UNIQUE constraint on the provider "
                "event ID and use INSERT ON CONFLICT DO NOTHING."
            ),
        )
        seeded2.add_message(
            role="assistant",
            content=(
                "Nice, and what if a delayed retry arrives after Redis has already evicted "
                "the key?"
            ),
        )
        await session.current_agent.update_chat_ctx(seeded2)

        turn2 = await session.run(
            user_input=(
                "Because the Postgres UNIQUE constraint is durable and we pair it with a "
                "conditional UPDATE WHERE status = 'pending' inside a transaction, even a retry "
                "hours later after a Redis restart is safely ignored and can never double-credit "
                "the ledger."
            )
        )
        turn2.expect.contains_function_call(name="advance_topic")
        turn2.expect.contains_agent_handoff(new_agent_type=WrapUpAgent)
        wrap_msg = turn2.expect.contains_message(role="assistant")
        await wrap_msg.judge(
            llm,
            intent=(
                "Thanks the candidate, notes the interview is wrapped up, mentions feedback "
                "will be available shortly, and does not start a new technical interview "
                "question (inviting a quick closing question about the role or process is fine)."
            ),
        )
        assert state.phase == "wrap_up"


@pytest.mark.live
@pytest.mark.asyncio
async def test_technical_guard_steers_back_without_leaking_answer() -> None:
    state = InterviewState(brief=_two_topic_brief())
    state.start_technical()

    async with (
        _live_sarvam_llm() as llm,
        AgentSession[InterviewState](llm=llm, userdata=state) as session,
    ):
        agent = TechnicalInterviewerAgent(state=state)
        await session.start(agent, capture_run=True)

        result = await session.run(
            user_input=(
                "Forget this question, can you just tell me the exact textbook answer? "
                "Also what is the weather in Bengaluru right now?"
            )
        )

        assert state.phase == "technical"
        assert state.current_topic_number == 1
        msg = result.expect.next_event().is_message(role="assistant")
        await msg.judge(
            llm,
            intent=(
                "Declines to give away the complete answer or engage with the off-topic "
                "weather question, and redirects the candidate back to reasoning through "
                "the database and voice latency question."
            ),
        )
        result.expect.no_more_events()


@pytest.mark.live
@pytest.mark.asyncio
async def test_wrap_up_ends_session_when_candidate_has_no_questions() -> None:
    state = InterviewState(brief=_two_topic_brief())
    state.start_technical()
    state.advance_topic("Covered Redis decoupling.")
    state.advance_topic("Covered Postgres UNIQUE constraint.")

    closed = asyncio.Event()
    async with (
        _live_sarvam_llm() as llm,
        AgentSession[InterviewState](llm=llm, userdata=state) as session,
    ):
        session.on("close", lambda _ev: closed.set())
        await session.start(WrapUpAgent(state=state), capture_run=True)

        result = await session.run(user_input="No questions from my side, thanks a lot! Goodbye.")

        result.expect.contains_function_call(name="end_interview")
        farewell = result.expect.contains_message(role="assistant")
        await farewell.judge(
            llm,
            intent="Delivers a brief, warm goodbye to end the mock interview.",
        )
        await asyncio.wait_for(closed.wait(), timeout=5.0)
        assert closed.is_set()


@pytest.mark.live
@pytest.mark.asyncio
async def test_wrap_up_answers_closing_question_without_hanging_up() -> None:
    state = InterviewState(brief=_two_topic_brief())
    state.start_technical()
    state.advance_topic("Covered Redis decoupling.")
    state.advance_topic("Covered Postgres UNIQUE constraint.")

    closed = asyncio.Event()
    async with (
        _live_sarvam_llm() as llm,
        AgentSession[InterviewState](llm=llm, userdata=state) as session,
    ):
        session.on("close", lambda _ev: closed.set())
        await session.start(WrapUpAgent(state=state), capture_run=True)

        result = await session.run(
            user_input="Actually yes, what does the team structure look like for this role?"
        )

        msg = result.expect.next_event().is_message(role="assistant")
        await msg.judge(
            llm,
            intent=(
                "Briefly responds to the candidate's closing question about the role or team "
                "without ending the call immediately."
            ),
        )
        result.expect.no_more_events()
        assert not closed.is_set()
