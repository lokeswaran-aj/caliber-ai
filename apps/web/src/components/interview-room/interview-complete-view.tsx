"use client";

import type { InterviewDetail } from "@/lib/intake-api";
import Link from "next/link";

export interface InterviewCompleteViewProps {
  interview: InterviewDetail;
}

function formatDuration(
  startedAt: string | null,
  endedAt: string | null,
): string | null {
  if (!startedAt || !endedAt) {
    return null;
  }
  const startMs = Date.parse(startedAt);
  const endMs = Date.parse(endedAt);
  if (Number.isNaN(startMs) || Number.isNaN(endMs) || endMs < startMs) {
    return null;
  }
  const totalSec = Math.round((endMs - startMs) / 1000);
  if (totalSec < 60) {
    return `${totalSec}s`;
  }
  const mins = Math.floor(totalSec / 60);
  const secs = totalSec % 60;
  return secs > 0 ? `${mins}m ${secs}s` : `${mins}m`;
}

export function InterviewCompleteView({
  interview,
}: InterviewCompleteViewProps) {
  const actualDuration = formatDuration(
    interview.started_at,
    interview.ended_at,
  );

  return (
    <div className="max-w-2xl space-y-6">
      <div className="space-y-1.5">
        <p className="text-xs font-medium text-success">Interview completed</p>
        <h2 className="text-xl font-semibold tracking-tight text-foreground sm:text-2xl">
          Thanks for completing your mock interview
        </h2>
        <p className="text-sm text-muted">
          {[interview.role_title, interview.company_name]
            .filter(Boolean)
            .join(", ")}
        </p>
      </div>

      <dl className="grid grid-cols-1 gap-4 border-y border-separator py-4 text-sm sm:grid-cols-3">
        <div>
          <dt className="text-xs text-muted">Role</dt>
          <dd className="mt-0.5 font-medium text-foreground">
            {interview.role_title}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-muted">Target length</dt>
          <dd className="mt-0.5 font-medium tabular-nums text-foreground">
            {interview.target_duration_min} min
          </dd>
        </div>
        <div>
          <dt className="text-xs text-muted">
            {actualDuration ? "Duration" : "Status"}
          </dt>
          <dd className="mt-0.5 font-medium tabular-nums text-foreground">
            {actualDuration ?? "Completed"}
          </dd>
        </div>
      </dl>

      <div className="space-y-1">
        <h3 className="text-sm font-semibold text-foreground">
          Your report &amp; recording
        </h3>
        <p className="max-w-[58ch] text-sm leading-relaxed text-muted">
          Review your rubric scores, topic-by-topic feedback, synced call
          recording, and full transcript.
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-3 border-t border-separator pt-5">
        <Link
          href={`/interviews/${interview.id}/report`}
          className="keyboard-focus pressable inline-flex h-10 items-center justify-center rounded-lg bg-accent px-4 text-sm font-medium text-accent-foreground transition-opacity hover:opacity-90"
        >
          View report &amp; recording
        </Link>
        <Link
          href="/interviews/new/resume"
          className="keyboard-focus inline-flex h-10 items-center justify-center rounded-lg border border-border bg-background px-4 text-sm font-medium text-foreground transition-colors hover:bg-surface-secondary"
        >
          Start another interview
        </Link>
        <Link
          href="/dashboard"
          className="keyboard-focus text-link inline-flex h-10 items-center justify-center px-2 text-sm font-medium text-muted hover:text-foreground"
        >
          Back to dashboard
        </Link>
      </div>
    </div>
  );
}
