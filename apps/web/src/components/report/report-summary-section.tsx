"use client";

import { MemoryUpdatesSection } from "@/components/report/memory-updates-section";
import {
  formatDurationLabel,
  getRubricItems,
  getVerdictMeta,
} from "@/components/report/report-helpers";
import { SpokenDebriefStrip } from "@/components/report/spoken-debrief-strip";
import type { DebriefStatus, InterviewReportData } from "@/lib/intake-api";
import { Chip } from "@heroui/react";
import type { RefObject } from "react";

export interface ReportSummarySectionProps {
  report: InterviewReportData;
  durationSec: number | null;
  targetDurationMin: number;
  parentScore?: number | null;
  parentRoundNumber?: number | null;
  debriefAudioRef?: RefObject<HTMLAudioElement | null>;
  debriefStatus?: DebriefStatus | null;
  hasDebriefAudio?: boolean;
  debriefAudioUrl?: string | null;
  debriefDurationSec?: number | null;
  debriefErrorMessage?: string | null;
  isGeneratingDebrief?: boolean;
  debriefRequestError?: string | null;
  debriefPollingTimedOut?: boolean;
  onGenerateDebrief?: () => void;
  onCheckDebriefStatus?: () => void;
  onDebriefPlayStart?: () => void;
}

export function ReportSummarySection({
  report,
  durationSec,
  targetDurationMin,
  parentScore = null,
  parentRoundNumber = null,
  debriefAudioRef,
  debriefStatus = null,
  hasDebriefAudio = false,
  debriefAudioUrl = null,
  debriefDurationSec = null,
  debriefErrorMessage = null,
  isGeneratingDebrief = false,
  debriefRequestError = null,
  debriefPollingTimedOut = false,
  onGenerateDebrief,
  onCheckDebriefStatus,
  onDebriefPlayStart,
}: ReportSummarySectionProps) {
  const verdict = getVerdictMeta(report.verdict);
  const rubricItems = getRubricItems(report.rubric);
  const durationLabel = formatDurationLabel(durationSec);
  const coveredCount = report.topics.filter((t) => t.covered).length;
  const totalTopics = report.topics.length;
  const scoreDelta =
    parentScore !== null && parentScore !== undefined
      ? report.overall_score - parentScore
      : null;

  return (
    <section aria-labelledby="report-summary-heading" className="space-y-8">
      {/* Editorial scorecard hero */}
      <div className="space-y-5">
        <div className="flex flex-wrap items-end justify-between gap-6">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2.5">
              <Chip color={verdict.chipColor} variant="soft" size="md">
                <Chip.Label>{verdict.label}</Chip.Label>
              </Chip>
              <span className="text-xs tabular-nums text-muted">
                {coveredCount} of {totalTopics}{" "}
                {totalTopics === 1 ? "topic" : "topics"} covered
              </span>
            </div>
            <h2
              id="report-summary-heading"
              className="text-xs font-medium uppercase tracking-wider text-muted"
            >
              Executive assessment
            </h2>
          </div>

          <div className="flex flex-col items-end text-right">
            <div className="flex items-baseline gap-1">
              <span className="type-display font-[var(--font-special-gothic)] text-5xl tabular-nums text-foreground sm:text-6xl">
                {report.overall_score}
              </span>
              <span className="font-mono text-sm tabular-nums text-muted">
                /100
              </span>
            </div>
            {scoreDelta !== null ? (
              <span
                className={`mt-1 font-mono text-xs font-medium tabular-nums ${
                  scoreDelta > 0
                    ? "text-success"
                    : scoreDelta < 0
                      ? "text-danger"
                      : "text-muted"
                }`}
              >
                {scoreDelta > 0
                  ? `+${scoreDelta}`
                  : scoreDelta < 0
                    ? `−${Math.abs(scoreDelta)}`
                    : "±0"}{" "}
                vs Round {parentRoundNumber ?? 1}
              </span>
            ) : null}
          </div>
        </div>

        <p className="max-w-[66ch] text-[15px] leading-relaxed text-foreground">
          {report.executive_summary}
        </p>

        {/* Hairline stat ledger */}
        <dl className="grid grid-cols-2 gap-y-3 border-y border-separator py-3.5 text-sm sm:grid-cols-4 sm:divide-x sm:divide-separator">
          <div className="sm:pr-4">
            <dt className="text-[11px] font-medium uppercase tracking-wider text-muted">
              Duration
            </dt>
            <dd className="mt-0.5 font-medium tabular-nums text-foreground">
              {durationLabel ?? `${targetDurationMin}m target`}
            </dd>
          </div>
          <div className="sm:px-4">
            <dt className="text-[11px] font-medium uppercase tracking-wider text-muted">
              Target length
            </dt>
            <dd className="mt-0.5 font-medium tabular-nums text-foreground">
              {targetDurationMin} min
            </dd>
          </div>
          <div className="sm:px-4">
            <dt className="text-[11px] font-medium uppercase tracking-wider text-muted">
              Nudges needed
            </dt>
            <dd className="mt-0.5 font-medium tabular-nums text-foreground">
              {report.total_nudges}
            </dd>
          </div>
          <div className="sm:pl-4">
            <dt className="text-[11px] font-medium uppercase tracking-wider text-muted">
              Times stuck
            </dt>
            <dd className="mt-0.5 font-medium tabular-nums text-foreground">
              {report.total_stuck}
            </dd>
          </div>
        </dl>

        {debriefAudioRef && onGenerateDebrief ? (
          <SpokenDebriefStrip
            audioRef={debriefAudioRef}
            debriefStatus={debriefStatus}
            hasDebriefAudio={hasDebriefAudio}
            debriefAudioUrl={debriefAudioUrl}
            debriefDurationSec={debriefDurationSec}
            debriefErrorMessage={debriefErrorMessage}
            isGeneratingRequest={isGeneratingDebrief}
            requestError={debriefRequestError}
            pollingTimedOut={debriefPollingTimedOut}
            onGenerate={onGenerateDebrief}
            onCheckStatus={onCheckDebriefStatus}
            onPlayStart={onDebriefPlayStart}
          />
        ) : null}
      </div>

      {/* Rubric breakdown — discrete 5-segment architectural meters */}
      <div className="space-y-4 border-b border-separator pb-7">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h3 className="text-xs font-medium uppercase tracking-wider text-muted">
            Rubric breakdown
          </h3>
          <span className="text-xs text-muted">1 weak – 5 strong</span>
        </div>

        <div className="grid grid-cols-1 gap-x-8 gap-y-4 sm:grid-cols-2">
          {rubricItems.map((item) => {
            const filledClass =
              item.score >= 4
                ? "bg-success"
                : item.score === 3
                  ? "bg-warning"
                  : "bg-danger";
            return (
              <div key={item.key} className="space-y-2">
                <div className="flex items-baseline justify-between gap-2 text-sm">
                  <span className="font-medium text-foreground">
                    {item.label}
                  </span>
                  <span className="font-mono text-xs font-semibold tabular-nums text-foreground">
                    {item.score}
                    <span className="font-normal text-muted">/5</span>
                  </span>
                </div>
                <div
                  role="meter"
                  aria-label={item.label}
                  aria-valuemin={1}
                  aria-valuemax={5}
                  aria-valuenow={item.score}
                  className="grid grid-cols-5 gap-1.5"
                >
                  {Array.from({ length: 5 }).map((_, segIdx) => (
                    <span
                      key={segIdx}
                      aria-hidden="true"
                      className={`h-1.5 rounded-[2px] ${
                        segIdx < item.score
                          ? filledClass
                          : "bg-surface-tertiary"
                      }`}
                    />
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Strengths & Priority Gaps — flat two-column editorial ledger */}
      <div className="grid grid-cols-1 gap-6 border-b border-separator pb-7 md:grid-cols-2 md:gap-0 md:divide-x md:divide-separator">
        <div className="space-y-3 md:pr-6">
          <h3 className="text-xs font-medium uppercase tracking-wider text-muted">
            Key strengths
          </h3>
          {report.strengths.length === 0 ? (
            <p className="text-sm text-muted">
              No standout strengths recorded for this session.
            </p>
          ) : (
            <ul className="space-y-2.5 text-sm leading-relaxed text-foreground">
              {report.strengths.map((item, idx) => (
                <li key={idx} className="flex items-start gap-2.5">
                  <span
                    aria-hidden="true"
                    className="mt-0.5 shrink-0 font-mono text-xs font-semibold text-success"
                  >
                    +
                  </span>
                  <span>{item}</span>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="space-y-3 border-t border-separator pt-5 md:border-t-0 md:pl-6 md:pt-0">
          <h3 className="text-xs font-medium uppercase tracking-wider text-muted">
            Priority gaps to close
          </h3>
          {report.improvements.length === 0 ? (
            <p className="text-sm text-muted">No critical gaps flagged.</p>
          ) : (
            <ul className="space-y-2.5 text-sm leading-relaxed text-foreground">
              {report.improvements.map((item, idx) => (
                <li key={idx} className="flex items-start gap-2.5">
                  <span
                    aria-hidden="true"
                    className="mt-0.5 shrink-0 font-mono text-xs font-semibold text-danger"
                  >
                    −
                  </span>
                  <span>{item}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      {/* Next-round focus — left-ruled editorial callout */}
      {report.next_round_focus.length > 0 ? (
        <div className="border-l-2 border-foreground pl-4">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h3 className="text-xs font-medium uppercase tracking-wider text-foreground">
              Focus for your next round
            </h3>
            <span className="text-xs text-muted">
              Sharpen before retrying
            </span>
          </div>
          <ol className="mt-3 space-y-2 text-sm leading-relaxed text-foreground">
            {report.next_round_focus.map((item, idx) => (
              <li key={idx} className="flex items-baseline gap-3">
                <span className="shrink-0 font-mono text-xs tabular-nums text-muted">
                  {String(idx + 1).padStart(2, "0")}
                </span>
                <span>{item}</span>
              </li>
            ))}
          </ol>
        </div>
      ) : null}

      {/* Cross-interview memory updates */}
      <MemoryUpdatesSection
        extractedMemories={report.extracted_memories}
        memoryResolutions={report.memory_resolutions}
      />
    </section>
  );
}
