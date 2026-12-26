"use client";

import type { InterviewDetail } from "@/lib/intake-api";
import { Card, Chip, Separator } from "@heroui/react";
import Link from "next/link";

export interface InterviewCompleteViewProps {
  interview: InterviewDetail;
}

function formatDuration(startedAt: string | null, endedAt: string | null): string | null {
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
    <Card className="mx-auto w-full max-w-2xl">
      <Card.Header className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Chip color="success" variant="soft" size="sm">
            Interview Completed
          </Chip>
          {actualDuration ? (
            <span className="font-mono text-xs text-muted">
              Duration: {actualDuration}
            </span>
          ) : null}
        </div>
        <Card.Title className="text-2xl">
          Thanks for completing your mock interview
        </Card.Title>
        <Card.Description>
          {interview.role_title}
          {interview.company_name ? ` · ${interview.company_name}` : ""}
        </Card.Description>
      </Card.Header>

      <Card.Content className="space-y-5">
        <dl className="grid grid-cols-1 gap-3 rounded-xl border border-separator bg-surface-secondary/50 p-4 text-sm sm:grid-cols-3">
          <div>
            <dt className="text-xs font-medium text-muted">Role</dt>
            <dd className="mt-0.5 font-medium text-foreground">
              {interview.role_title}
            </dd>
          </div>
          <div>
            <dt className="text-xs font-medium text-muted">Target Length</dt>
            <dd className="mt-0.5 font-medium text-foreground">
              {interview.target_duration_min} min
            </dd>
          </div>
          <div>
            <dt className="text-xs font-medium text-muted">
              {actualDuration ? "Duration" : "Status"}
            </dt>
            <dd className="mt-0.5 font-medium text-foreground">
              {actualDuration ?? "Completed"}
            </dd>
          </div>
        </dl>

        <div className="rounded-xl border border-separator bg-surface p-4 text-sm leading-relaxed text-muted">
          <p className="font-medium text-foreground">What happens next</p>
          <p className="mt-1 text-xs leading-relaxed">
            Your interview is complete. Detailed rubric scoring, synced audio
            playback, and transcript reports are coming soon.
          </p>
        </div>

        <Separator />

        <div className="flex flex-wrap items-center justify-between gap-3">
          <Link
            href="/dashboard"
            className="inline-flex h-10 items-center justify-center rounded-full border border-separator bg-surface px-5 text-sm font-medium text-foreground transition-colors hover:bg-surface-secondary"
          >
            Back to Dashboard
          </Link>
          <Link
            href="/interviews/new"
            className="inline-flex h-10 items-center justify-center rounded-full bg-accent px-5 text-sm font-medium text-accent-foreground transition-opacity hover:opacity-90"
          >
            Start Another Mock Interview
          </Link>
        </div>
      </Card.Content>
    </Card>
  );
}
