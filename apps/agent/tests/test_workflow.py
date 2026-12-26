from __future__ import annotations

import asyncio
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest
from livekit.agents import AgentSession, ChatContext, ChatMessage
from livekit.plugins import sarvam

from caliber_agent.agents import IntroAgent, TechnicalInterviewerAgent, WrapUpAgent
from caliber_agent.config import get_settings
from caliber_agent.fixtures import InterviewBrief
from caliber_agent.prompts import (
    INTERVIEWER_NAME,
    build_intro_instructions,
    build_technical_instructions,
    build_wrap_up_instructions,
    resolve_interviewer_title,
)
from caliber_agent.state import InterviewState


def _live_sarvam_llm() -> sarvam.LLM:
    settings = get_settings()
    if not settings.sarvam_api_key:
        pytest.skip("SARVAM_API_KEY not configured in .env")
    return sarvam.LLM(
        model="sarvam-105b-conversations",
        api_key=settings.sarvam_api_key,
    )


# ---------------------------------------------------------------------------
# Fast deterministic prompt & offline agent unit tests (no network)
# ---------------------------------------------------------------------------


def test_resolve_interviewer_title_steps_above_candidate_role() -> None:
    assert resolve_interviewer_title("Software Engineer Intern") == "Senior Engineer"
    assert resolve_interviewer_title("Junior Frontend Engineer") == "Senior Engineer"
    assert resolve_interviewer_title("Senior Backend Engineer") == "Staff Engineer"
    assert resolve_interviewer_title("Software Development Engineer 2, Model API Platform") == (
        "Staff Engineer"
    )
    assert resolve_interviewer_title("Staff AI Engineer") == "Principal Engineer"
    assert resolve_interviewer_title("Senior Staff Engineer") == "Principal Engineer"
    assert resolve_interviewer_title("Principal ML Engineer") == "Director of Engineering"
    assert resolve_interviewer_title("Engineering Manager") == "VP of Engineering"


def test_intro_prompt_includes_persona_higher_title_and_voice_rules(
    sample_brief: InterviewBrief,
) -> None:
    sample_brief.role_title = "Senior Backend Engineer"
    state = InterviewState(brief=sample_brief)

    prompt = build_intro_instructions(state)

    assert "Sam" in prompt
    assert INTERVIEWER_NAME in prompt
    assert "Senior Backend Engineer" in prompt
    assert "Staff Engineer" in prompt
    assert 'never call yourself a\n   "technical interviewer"' in prompt.lower()
    assert "start_technical_round" in prompt
    assert "markdown" in prompt.lower()


def test_technical_prompt_scopes_to_active_topic_and_includes_memory_probe(
    sample_brief: InterviewBrief,
) -> None:
    state = InterviewState(brief=sample_brief)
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


def test_wrap_up_prompt_summarizes_completed_topics_without_promising_report(
    sample_brief: InterviewBrief,
) -> None:
    state = InterviewState(brief=sample_brief)
    state.start_technical()
    state.advance_topic("Strong explanation of Redis worker decoupling.")
    state.advance_topic("Fixed past mistake with Postgres UNIQUE constraint.")

    prompt = build_wrap_up_instructions(state)

    assert "Sam" in prompt
    assert "Voice Worker Isolation" in prompt
    assert "Webhook Idempotency" in prompt
    assert "end_interview" in prompt
    assert "numeric score" in prompt.lower()
    assert "session has been saved" not in prompt.lower()
    assert "do not claim recordings are saved" in prompt.lower()
    assert "do not" in prompt.lower() and "written report" in prompt.lower()


def test_technical_prompt_does_not_leak_unmatched_memory_probe(
    sample_brief: InterviewBrief,
) -> None:
    sample_brief.topics[1].title = "Completely Different Topic"
    state = InterviewState(brief=sample_brief)
    state.start_technical()
    state.advance_topic("Finished topic 1.")

    prompt = build_technical_instructions(state)
    assert "Only checked Redis cache" not in prompt


async def test_technical_on_user_turn_completed_injects_over_budget_notice_once(
    make_clock: Callable[[float], Any],
    sample_brief: InterviewBrief,
) -> None:
    clock = make_clock(1_000.0)
    state = InterviewState(brief=sample_brief, clock=clock)
    state.start_technical()
    agent = TechnicalInterviewerAgent(state=state)
    msg = ChatMessage(role="user", content=["We used Redis."])

    # Before reaching 4-minute target: no pacing notice injected
    clock.advance(120.0)
    turn_ctx_early = ChatContext()
    await agent.on_user_turn_completed(turn_ctx_early, msg)
    assert turn_ctx_early.items == []

    # Crosses 4-minute target: injects one system pacing notice
    clock.advance(130.0)
    turn_ctx_over = ChatContext()
    await agent.on_user_turn_completed(turn_ctx_over, msg)
    assert len(turn_ctx_over.items) == 1
    injected = turn_ctx_over.items[0]
    assert isinstance(injected, ChatMessage)
    assert injected.role == "system"
    assert "advance_topic" in (injected.text_content or "")

    # Subsequent turn on the same topic does not duplicate the notice
    clock.advance(30.0)
    turn_ctx_repeat = ChatContext()
    await agent.on_user_turn_completed(turn_ctx_repeat, msg)
    assert turn_ctx_repeat.items == []


async def test_advance_topic_guards_parallel_calls_in_same_speech_handle(
    monkeypatch: pytest.MonkeyPatch,
    sample_brief: InterviewBrief,
) -> None:
    state = InterviewState(brief=sample_brief)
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


async def test_intro_agent_runs_on_ready_before_greeting_with_persona(
    monkeypatch: pytest.MonkeyPatch,
    sample_brief: InterviewBrief,
) -> None:
    sample_brief.role_title = "Senior Backend Engineer"
    state = InterviewState(brief=sample_brief)
    order: list[str] = []
    captured_instructions: list[str] = []

    async def _on_ready() -> None:
        order.append("on_ready")

    class _FakeSession:
        async def generate_reply(self, *, instructions: str) -> None:
            captured_instructions.append(instructions)
            order.append("generate_reply")

    agent = IntroAgent(state=state, on_ready=_on_ready)
    monkeypatch.setattr(IntroAgent, "session", property(lambda _self: _FakeSession()))

    await agent.on_enter()
    assert order == ["on_ready", "generate_reply"]
    assert "alexa, a staff engineer" in captured_instructions[0].lower()
    assert "do not call yourself a 'technical interviewer'" in captured_instructions[0].lower()


async def test_wrap_up_agent_greeting_does_not_claim_saved_or_report(
    monkeypatch: pytest.MonkeyPatch,
    sample_brief: InterviewBrief,
) -> None:
    state = InterviewState(brief=sample_brief)
    captured_instructions: list[str] = []

    class _FakeSession:
        async def generate_reply(self, *, instructions: str) -> None:
            captured_instructions.append(instructions)

    agent = WrapUpAgent(state=state)
    monkeypatch.setattr(WrapUpAgent, "session", property(lambda _self: _FakeSession()))

    await agent.on_enter()
    assert len(captured_instructions) == 1
    lowered = captured_instructions[0].lower()
    assert "complete" in lowered
    assert "saved" not in lowered
    assert "report" not in lowered


async def test_technical_agent_on_enter_and_prompts_forbid_reciting_verbose_notes(
    monkeypatch: pytest.MonkeyPatch,
    sample_brief: InterviewBrief,
) -> None:
    state = InterviewState(brief=sample_brief)
    state.start_technical()

    intro_prompt = build_intro_instructions(state).lower()
    tech_prompt = build_technical_instructions(state).lower()
    assert "2 to 5 word" in intro_prompt
    assert "2 to 5 word" in tech_prompt
    assert "never recite resume bullet points" in tech_prompt
    assert "do not read aloud verbatim" in tech_prompt

    captured_instructions: list[str] = []

    class _FakeSession:
        async def generate_reply(self, *, instructions: str) -> None:
            captured_instructions.append(instructions)

    agent = TechnicalInterviewerAgent(state=state)
    monkeypatch.setattr(
        TechnicalInterviewerAgent, "session", property(lambda _self: _FakeSession())
    )

    await agent.on_enter()
    assert len(captured_instructions) == 1
    lowered = captured_instructions[0].lower()
    assert "2 to 5 word" in lowered
    assert "under 25 words" in lowered
    assert "do not read out" in lowered
    assert sample_brief.topics[0].title.lower() not in lowered


# ---------------------------------------------------------------------------
# LiveKit AgentSession workflow tests against real sarvam-105b-conversations
# ---------------------------------------------------------------------------


@pytest.mark.live
async def test_intro_hands_off_to_technical_when_candidate_is_ready(
    sample_brief: InterviewBrief,
) -> None:
    state = InterviewState(brief=sample_brief)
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
async def test_technical_nudges_vague_answer_instead_of_advancing(
    sample_brief: InterviewBrief,
) -> None:
    state = InterviewState(brief=sample_brief)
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
async def test_technical_advances_topics_and_hands_off_to_wrap_up(
    sample_brief: InterviewBrief,
) -> None:
    state = InterviewState(brief=sample_brief)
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
                "Nice, and what if a delayed retry arrives after Redis has already evicted the key?"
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
                "Thanks the candidate, notes the interview is complete, does not promise an "
                "immediate written report or numeric score, and does not start a new technical "
                "interview question (inviting a quick closing question about the role or process "
                "is fine)."
            ),
        )
        assert state.phase == "wrap_up"


@pytest.mark.live
async def test_technical_guard_steers_back_without_leaking_answer(
    sample_brief: InterviewBrief,
) -> None:
    state = InterviewState(brief=sample_brief)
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
async def test_wrap_up_ends_session_when_candidate_has_no_questions(
    sample_brief: InterviewBrief,
) -> None:
    state = InterviewState(brief=sample_brief)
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


@pytest.mark.live
async def test_wrap_up_answers_closing_question_without_hanging_up(
    sample_brief: InterviewBrief,
) -> None:
    state = InterviewState(brief=sample_brief)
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
