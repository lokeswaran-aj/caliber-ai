"use client";

import { InlineSpinner } from "@/components/inline-spinner";
import type { ReportStatus } from "@/lib/intake-api";
import { Alert, Button } from "@heroui/react";
import Link from "next/link";

export function ReportProcessingView({
  status,
  pollingTimedOut,
  onCheckStatus,
}: {
  status: ReportStatus;
  pollingTimedOut: boolean;
  onCheckStatus: () => void;
}) {
  return (
    <section
      role="status"
      aria-live="polite"
      className="border-l-2 border-foreground py-1 pl-5"
    >
      <div className="flex items-start gap-3">
        <InlineSpinner className="mt-0.5 size-4 shrink-0 text-foreground" />
        <div className="space-y-1.5">
          <h2 className="type-heading font-[var(--font-special-gothic)] text-lg text-foreground">
            {pollingTimedOut
              ? "Report generation is taking longer than expected"
              : status === "generating"
                ? "Grading your interview transcript…"
                : "Finalizing recording and queueing your evaluation…"}
          </h2>
          <p className="max-w-[58ch] text-sm leading-relaxed text-muted">
            {pollingTimedOut
              ? "Auto-refresh paused after 3 minutes. Check again to see if your report is ready."
              : "Caliber is reviewing every technical topic, checking where nudges were needed, and writing evidence-backed feedback. This page updates automatically."}
          </p>
          {pollingTimedOut ? (
            <div className="pt-2">
              <Button size="sm" variant="secondary" onPress={onCheckStatus}>
                Check status now
              </Button>
            </div>
          ) : null}
        </div>
      </div>
    </section>
  );
}

export function ReportTooShortView({ reason }: { reason: string | null }) {
  const cleanedReason = reason
    ?.replace(/^Session was too short\s*[—-]\s*no report generated\.?\s*/i, "")
    .trim();

  return (
    <section
      aria-labelledby="report-too-short-heading"
      className="space-y-4 border-l-2 border-separator py-1 pl-5"
    >
      <div className="space-y-1.5">
        <p className="text-[11px] font-medium uppercase tracking-wider text-muted">
          No report generated
        </p>
        <h2
          id="report-too-short-heading"
          className="type-heading font-[var(--font-special-gothic)] text-xl text-foreground"
        >
          Session was too short — no report generated
        </h2>
        <p className="max-w-[60ch] text-sm leading-relaxed text-muted">
          {cleanedReason ||
            "Complete at least half of the planned topics or session duration so Caliber has enough technical signal to grade your performance fairly."}
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-3 pt-1">
        <Link
          href="/interviews/new/resume"
          className="keyboard-focus pressable inline-flex h-9 items-center justify-center rounded-lg bg-accent px-4 text-sm font-medium text-accent-foreground transition-opacity hover:opacity-90"
        >
          Start another interview
        </Link>
        <Link
          href="/dashboard"
          className="keyboard-focus text-link rounded-sm text-sm font-medium text-muted hover:text-foreground"
        >
          Back to dashboard
        </Link>
      </div>
    </section>
  );
}

export function ReportFailedView({
  errorMessage,
  canRetry = true,
  isRetrying,
  onRetry,
}: {
  errorMessage: string | null;
  canRetry?: boolean;
  isRetrying: boolean;
  onRetry: () => void;
}) {
  return (
    <div className="space-y-4">
      <Alert status="danger" role="alert">
        <Alert.Indicator />
        <Alert.Content>
          <Alert.Title>We couldn’t generate your interview report</Alert.Title>
          <Alert.Description>
            {errorMessage ??
              (canRetry
                ? "Something went wrong while evaluating your transcript. Your transcript and recording are safely saved — you can retry now."
                : "No transcript was saved for this interview, so a report cannot be generated.")}
          </Alert.Description>
        </Alert.Content>
      </Alert>
      <div className="flex flex-wrap items-center gap-3">
        {canRetry ? (
          <Button
            variant="primary"
            size="sm"
            isPending={isRetrying}
            onPress={onRetry}
          >
            {({ isPending }) => (
              <>
                {isPending ? <InlineSpinner /> : null}
                {isPending ? "Retrying evaluation…" : "Retry evaluation"}
              </>
            )}
          </Button>
        ) : null}
        <Link
          href="/dashboard"
          className="keyboard-focus text-link rounded-sm text-sm font-medium text-muted hover:text-foreground"
        >
          Back to dashboard
        </Link>
      </div>
    </div>
  );
}
