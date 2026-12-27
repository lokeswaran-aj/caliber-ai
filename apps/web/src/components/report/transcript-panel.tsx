"use client";

import { formatTimestamp } from "@/components/report/report-helpers";
import type { InterviewEvent, TranscriptTurn } from "@/lib/intake-api";
import { useEffect, useRef } from "react";

export interface HighlightTurnRequest {
  turnIndex: number;
  seq: number;
}

export interface TranscriptPanelProps {
  turns: readonly TranscriptTurn[];
  events: readonly InterviewEvent[];
  topicTitles?: Readonly<Record<string, string>>;
  activeTurnIndex: number | null;
  highlightRequest: HighlightTurnRequest | null;
  hasAudio: boolean;
  isPlaying?: boolean;
  isPendingReport?: boolean;
  onSelectTurn: (turn: TranscriptTurn) => void;
}

function humanizeTopicSlug(slug: string): string {
  const cleaned = slug.replace(/^topic[-_]/i, "").replace(/[-_]+/g, " ").trim();
  if (!cleaned) {
    return slug;
  }
  return cleaned.charAt(0).toUpperCase() + cleaned.slice(1);
}

export function TranscriptPanel({
  turns,
  events,
  topicTitles,
  activeTurnIndex,
  highlightRequest,
  hasAudio,
  isPlaying = false,
  isPendingReport = false,
  onSelectTurn,
}: TranscriptPanelProps) {
  const listRef = useRef<HTMLOListElement | null>(null);
  const turnElementRefs = useRef<Map<number, HTMLLIElement>>(new Map());
  const highlightedTurnIndex = highlightRequest?.turnIndex ?? null;

  // Scroll only the transcript list container (never the whole page) on every jump click,
  // honoring prefers-reduced-motion.
  useEffect(() => {
    if (!highlightRequest) {
      return;
    }
    const listEl = listRef.current;
    const itemEl = turnElementRefs.current.get(highlightRequest.turnIndex);
    if (!listEl || !itemEl) {
      return;
    }

    const listRect = listEl.getBoundingClientRect();
    const itemRect = itemEl.getBoundingClientRect();
    const targetTop =
      itemRect.top - listRect.top + listEl.scrollTop - listEl.clientHeight / 3;
    const prefersReducedMotion =
      typeof window !== "undefined" &&
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    if (typeof listEl.scrollTo === "function") {
      listEl.scrollTo({
        top: Math.max(0, targetTop),
        behavior: prefersReducedMotion ? "auto" : "smooth",
      });
    } else {
      listEl.scrollTop = Math.max(0, targetTop);
    }
  }, [highlightRequest]);

  const topicLabels = new Map<string, string>();
  if (topicTitles) {
    for (const [topicId, title] of Object.entries(topicTitles)) {
      if (topicId && title) {
        topicLabels.set(topicId, title);
      }
    }
  }
  for (const event of events) {
    if (event.topic_id && event.summary && !topicLabels.has(event.topic_id)) {
      topicLabels.set(event.topic_id, event.summary);
    }
  }

  return (
    <section
      aria-labelledby="transcript-heading"
      className="flex flex-col border-t border-separator pt-6 lg:border-l lg:border-t-0 lg:pl-8 lg:pt-0"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-separator pb-3.5">
        <div>
          <h2
            id="transcript-heading"
            className="text-xs font-medium uppercase tracking-wider text-muted"
          >
            Transcript
          </h2>
          <p className="mt-0.5 text-xs text-muted">
            {hasAudio
              ? "Click any turn to jump the recording."
              : "Timestamped conversation log."}
          </p>
        </div>
        <span className="font-mono text-xs tabular-nums text-muted">
          {turns.length} {turns.length === 1 ? "turn" : "turns"}
        </span>
      </div>

      {turns.length === 0 ? (
        <div className="py-8 text-sm text-muted">
          {isPendingReport
            ? "Finalizing transcript…"
            : "No transcript turns were captured for this session."}
        </div>
      ) : (
        <ol
          ref={listRef}
          className="max-h-[42rem] overflow-y-auto py-2 lg:max-h-[calc(100dvh-14.5rem)]"
        >
          {turns.map((turn, idx) => {
            const isInterviewer = turn.speaker === "interviewer";
            const isActive = activeTurnIndex === turn.turn_index;
            const isHighlighted = highlightedTurnIndex === turn.turn_index;
            const prevTopicId = idx > 0 ? turns[idx - 1]?.topic_id : null;
            const showTopicDivider =
              Boolean(turn.topic_id) && turn.topic_id !== prevTopicId;

            return (
              <li
                key={turn.turn_index}
                ref={(node) => {
                  if (node) {
                    turnElementRefs.current.set(turn.turn_index, node);
                  } else {
                    turnElementRefs.current.delete(turn.turn_index);
                  }
                }}
                className="border-b border-separator/60 last:border-b-0"
              >
                {showTopicDivider && turn.topic_id ? (
                  <div className="flex items-center gap-2.5 pb-1 pt-3.5">
                    <span className="shrink-0 text-[11px] font-medium uppercase tracking-wider text-muted">
                      {topicLabels.get(turn.topic_id) ??
                        humanizeTopicSlug(turn.topic_id)}
                    </span>
                    <span
                      aria-hidden="true"
                      className="h-px flex-1 bg-separator"
                    />
                  </div>
                ) : null}

                <button
                  type="button"
                  onClick={() => onSelectTurn(turn)}
                  aria-current={isActive ? "true" : undefined}
                  className={`keyboard-focus group flex w-full flex-col gap-1 border-l-2 px-3 py-3 text-left transition-colors ${
                    isActive
                      ? "border-foreground bg-sky-soft/75"
                      : isHighlighted
                        ? "border-muted bg-surface-secondary/80"
                        : "border-transparent hover:bg-surface-secondary/50"
                  }`}
                >
                  <div className="flex w-full items-center justify-between gap-2 text-xs">
                    <span className="flex items-center gap-1.5">
                      {isActive && isPlaying ? (
                        <span
                          aria-hidden="true"
                          className="size-1.5 rounded-full bg-tomato"
                        />
                      ) : null}
                      <span
                        className={
                          isInterviewer
                            ? "font-semibold text-foreground"
                            : "font-medium text-muted"
                        }
                      >
                        {isInterviewer ? "Alexa" : "You"}
                      </span>
                      {turn.interrupted ? (
                        <span className="font-normal text-muted">
                          · interrupted
                        </span>
                      ) : null}
                    </span>

                    {turn.start_offset_sec !== null ? (
                      <span className="inline-flex items-center gap-1 font-mono text-[11px] tabular-nums text-muted transition-colors group-hover:text-foreground">
                        {hasAudio ? (
                          <svg
                            aria-hidden="true"
                            viewBox="0 0 12 12"
                            fill="currentColor"
                            className={`size-2 shrink-0 transition-opacity ${
                              isActive
                                ? "opacity-100"
                                : "opacity-0 group-hover:opacity-100"
                            }`}
                          >
                            <path d="M2.5 1.75v8.5l7.5-4.25-7.5-4.25Z" />
                          </svg>
                        ) : null}
                        {formatTimestamp(turn.start_offset_sec)}
                      </span>
                    ) : null}
                  </div>
                  <p className="text-sm leading-relaxed text-foreground">
                    {turn.content}
                  </p>
                </button>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
