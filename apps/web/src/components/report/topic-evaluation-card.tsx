"use client";

import { DisclosureIcon } from "@/components/disclosure-icon";
import {
  formatTimestamp,
  getTopicCategoryMeta,
} from "@/components/report/report-helpers";
import type { TopicEvaluation } from "@/lib/intake-api";

export interface TopicEvaluationCardProps {
  topic: TopicEvaluation;
  index?: number;
  hasAudio: boolean;
  onSeekToMoment: (offsetSec: number, turnIndex: number) => void;
}

export function TopicEvaluationCard({
  topic,
  index,
  hasAudio,
  onSeekToMoment,
}: TopicEvaluationCardProps) {
  const categoryMeta = getTopicCategoryMeta(topic.category);
  const pipColor =
    topic.score >= 4
      ? "bg-success"
      : topic.score === 3
        ? "bg-warning"
        : "bg-danger";

  return (
    <article className="py-6 first:pt-2">
      <div className={`border-l-[3px] pl-4 ${categoryMeta.stripeClassName}`}>
        {/* Header row */}
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0 space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              {typeof index === "number" ? (
                <span className="font-mono text-xs tabular-nums text-muted">
                  {String(index + 1).padStart(2, "0")}
                </span>
              ) : null}
              <span
                className={`inline-flex items-center rounded px-1.5 py-0.5 text-[11px] font-medium ${categoryMeta.badgeClassName}`}
              >
                {categoryMeta.label}
              </span>
              {!topic.covered ? (
                <span className="text-xs font-medium text-muted">
                  Not reached
                </span>
              ) : null}
              {topic.nudge_count > 0 ? (
                <span className="text-xs font-medium tabular-nums text-warning-soft-foreground">
                  {topic.nudge_count}{" "}
                  {topic.nudge_count === 1 ? "nudge" : "nudges"}
                </span>
              ) : null}
              {topic.stuck_count > 0 ? (
                <span className="text-xs font-medium tabular-nums text-danger">
                  Stuck {topic.stuck_count}×
                </span>
              ) : null}
            </div>
            <h3 className="type-heading font-[var(--font-special-gothic)] text-lg text-foreground">
              {topic.title}
            </h3>
          </div>

          <div className="shrink-0 text-right">
            {topic.covered ? (
              <div className="flex flex-col items-end gap-1">
                <span className="font-[var(--font-special-gothic)] text-xl font-semibold leading-none tabular-nums text-foreground">
                  {topic.score}
                  <span className="font-mono text-xs font-normal text-muted">
                    /5
                  </span>
                </span>
                <div
                  aria-hidden="true"
                  className="flex items-center gap-0.5"
                >
                  {Array.from({ length: 5 }).map((_, i) => (
                    <span
                      key={i}
                      className={`h-1 w-2.5 rounded-[1px] ${
                        i < topic.score ? pipColor : "bg-surface-tertiary"
                      }`}
                    />
                  ))}
                </div>
              </div>
            ) : (
              <span className="text-xs font-medium text-muted">Unscored</span>
            )}
          </div>
        </div>

        {/* What worked & Missing depth */}
        {(topic.what_went_well.length > 0 || topic.gaps.length > 0) && (
          <div className="mt-5 grid grid-cols-1 gap-5 text-sm sm:grid-cols-2 sm:gap-6">
            {topic.what_went_well.length > 0 ? (
              <div className="space-y-2">
                <h4 className="text-[11px] font-medium uppercase tracking-wider text-muted">
                  What worked
                </h4>
                <ul className="space-y-1.5 leading-relaxed text-foreground">
                  {topic.what_went_well.map((s, idx) => (
                    <li key={idx} className="flex items-start gap-2">
                      <span
                        aria-hidden="true"
                        className="mt-0.5 shrink-0 font-mono text-xs font-semibold text-success"
                      >
                        +
                      </span>
                      <span>{s}</span>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}

            {topic.gaps.length > 0 ? (
              <div className="space-y-2">
                <h4 className="text-[11px] font-medium uppercase tracking-wider text-muted">
                  Missing depth
                </h4>
                <ul className="space-y-1.5 leading-relaxed text-foreground">
                  {topic.gaps.map((g, idx) => (
                    <li key={idx} className="flex items-start gap-2">
                      <span
                        aria-hidden="true"
                        className="mt-0.5 shrink-0 font-mono text-xs font-semibold text-danger"
                      >
                        −
                      </span>
                      <span>{g}</span>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </div>
        )}

        {/* Evidence moments — flat timeline rows */}
        {topic.evidence.length > 0 ? (
          <div className="mt-5 space-y-2.5 border-t border-separator/80 pt-4">
            <h4 className="text-[11px] font-medium uppercase tracking-wider text-muted">
              Evidence from transcript
            </h4>
            <ul className="divide-y divide-separator/70">
              {topic.evidence.map((moment, idx) => (
                <li
                  key={`${moment.turn_index}-${idx}`}
                  className="py-3 first:pt-0.5 last:pb-0"
                >
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                    <button
                      type="button"
                      onClick={() =>
                        onSeekToMoment(moment.offset_sec, moment.turn_index)
                      }
                      className="keyboard-focus pressable inline-flex items-center gap-1.5 rounded bg-surface-secondary px-2 py-0.5 font-mono text-xs font-medium tabular-nums text-foreground transition-colors hover:bg-sky-soft"
                      aria-label={
                        hasAudio
                          ? `Play recording at ${formatTimestamp(moment.offset_sec)}`
                          : `Jump to transcript turn at ${formatTimestamp(moment.offset_sec)}`
                      }
                    >
                      <svg
                        aria-hidden="true"
                        viewBox="0 0 12 12"
                        fill="currentColor"
                        className="size-2.5 shrink-0"
                      >
                        <path d="M2.5 1.75v8.5l7.5-4.25-7.5-4.25Z" />
                      </svg>
                      <span>{formatTimestamp(moment.offset_sec)}</span>
                    </button>
                    <span className="text-xs text-muted">{moment.note}</span>
                  </div>
                  <blockquote className="mt-2 border-l-2 border-separator pl-3 text-[13px] leading-relaxed text-foreground/85">
                    “{moment.quote}”
                  </blockquote>
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        {/* Expandable ideal answer using Caliber's DisclosureIcon */}
        {topic.ideal_answer ? (
          <details className="group mt-4 border-t border-separator/80 pt-3.5">
            <summary className="keyboard-focus flex cursor-pointer list-none select-none items-center gap-1.5 rounded-sm text-xs font-medium text-foreground transition-colors hover:text-muted [&::-webkit-details-marker]:hidden">
              <DisclosureIcon />
              <span>Ideal senior-level answer</span>
            </summary>
            <p className="mt-2.5 pl-5.5 text-sm leading-relaxed text-muted">
              {topic.ideal_answer}
            </p>
          </details>
        ) : null}
      </div>
    </article>
  );
}
