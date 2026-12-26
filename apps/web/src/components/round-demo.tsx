"use client";

import { Nudges } from "@/components/nudges";
import { getTopicSource, withTimes } from "@/lib/topic-source";
import { type CSSProperties, useState } from "react";

/** Illustrative 15-minute round, taken from the PII-free agent fixture. */
const EXAMPLE_TOPICS = [
  {
    id: "voice-scaling",
    category: "resume_deep_dive",
    title: "Scaling real-time voice agents",
    target_minutes: 6,
    question:
      "Walk me through the hardest bottleneck you hit when scaling a live voice agent workload, and how you isolated real-time media from backend APIs.",
    nudges: [
      "What specifically started failing first when concurrency spiked?",
      "If Postgres writes slow down mid-call, how do you stop audio turns from stalling?",
      "Think about decoupling post-call persistence via a Redis queue versus inline DB writes.",
    ],
  },
  {
    id: "agent-architecture",
    category: "jd_technical",
    title: "Full-stack agent architecture",
    target_minutes: 5,
    question:
      "Users run long, multi-step AI agent workflows in your product. How do you stream state cleanly and recover if the browser disconnects?",
    nudges: [
      "What happens if the user refreshes the page halfway through step three?",
      "Would you keep the agent loop inside the HTTP request handler or in a separate worker?",
      "Consider persisting step checkpoints and letting the client resume an event stream from an offset.",
    ],
  },
  {
    id: "postgres-caching",
    category: "jd_technical",
    title: "Postgres and caching",
    target_minutes: 4,
    question:
      "You store millions of conversation turns and analytics reports in PostgreSQL. How would you design the schema, indexes, and Redis caching layer?",
    nudges: [
      "Why does OFFSET pagination get slower on deep pages?",
      "If a hot Redis key expires under 500 concurrent requests, what happens to Postgres?",
      "Think about composite indexes like (user_id, created_at DESC) and singleflight or TTL jitter.",
    ],
  },
] as const;

const TIMED_TOPICS = withTimes(EXAMPLE_TOPICS);

export function RoundDemo() {
  const [activeId, setActiveId] = useState<string>(EXAMPLE_TOPICS[0].id);
  const [nudgesShown, setNudgesShown] = useState(0);

  const active =
    EXAMPLE_TOPICS.find((topic) => topic.id === activeId) ?? EXAMPLE_TOPICS[0];

  return (
    <div>
      <div
        role="group"
        aria-label="Topics in the example round"
        className="lay-out flex flex-col gap-1 md:h-52 md:flex-row"
      >
        {TIMED_TOPICS.map(({ topic, start, end }) => {
          const source = getTopicSource(topic.category);
          const isActive = topic.id === activeId;
          return (
            <button
              key={topic.id}
              type="button"
              aria-pressed={isActive}
              onClick={() => {
                setActiveId(topic.id);
                setNudgesShown(0);
              }}
              style={
                {
                  flexGrow: topic.target_minutes,
                  "--block-height": `${topic.target_minutes * 1.5}rem`,
                } as CSSProperties
              }
              className={`keyboard-focus pressable relative flex min-h-(--block-height) min-w-0 flex-col justify-between overflow-hidden gap-4 rounded-xl p-4 text-left md:min-h-0 md:basis-0 md:p-5 ${source.blockClass} ${
                isActive
                  ? "after:absolute after:inset-x-4 after:bottom-2 after:h-1 after:rounded-full after:bg-current md:after:inset-x-5 md:after:bottom-2.5"
                  : "hover:shadow-[inset_0_0_0_2px_var(--ink)]"
              }`}
            >
              <span className="type-heading text-xl md:text-2xl">
                {topic.title}
              </span>
              <span className="flex flex-wrap items-baseline justify-between gap-x-3 text-sm md:text-base">
                <span className="tabular-nums">
                  {start} to {end} min
                </span>
                <span>{source.label}</span>
              </span>
            </button>
          );
        })}
      </div>

      <div className="mt-10 grid gap-8 md:mt-14 md:grid-cols-12 md:gap-10">
        <blockquote
          key={active.id}
          aria-live="polite"
          className="animate-uncover type-heading text-pretty text-2xl leading-snug md:col-span-7 md:min-h-52 md:text-[2rem]"
        >
          “{active.question}”
        </blockquote>

        <div className="md:col-span-5">
          <p className="text-muted">
            {nudgesShown === 0
              ? "Stuck? The interviewer nudges you one step at a time instead of giving you the answer."
              : "Each nudge gets a little more specific."}
          </p>
          <div className="mt-4">
            <Nudges
              nudges={active.nudges}
              shown={nudgesShown}
              onShownChange={setNudgesShown}
            />
          </div>
        </div>
      </div>
    </div>
  );
}
