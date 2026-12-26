"use client";

import { Alert, Button } from "@heroui/react";

export interface EnteringRoomStageProps {
  roleTitle: string;
  companyName: string | null;
  candidateName: string;
  isPreparing: boolean;
  pollingTimedOut: boolean;
  onCheckStatus: () => void;
  onCancel: () => void;
}

export function EnteringRoomStage({
  roleTitle,
  companyName,
  candidateName,
  isPreparing,
  pollingTimedOut,
  onCheckStatus,
  onCancel,
}: EnteringRoomStageProps) {
  const initials =
    candidateName
      .trim()
      .split(/\s+/)
      .slice(0, 2)
      .map((part) => part[0]?.toUpperCase() ?? "")
      .join("") || "YO";

  const statusHeadline = isPreparing
    ? pollingTimedOut
      ? "Preparation is taking longer than expected"
      : "Preparing your interview…"
    : "Connecting to room…";

  const statusDetail = isPreparing
    ? pollingTimedOut
      ? "Auto-refresh paused after 3 minutes. Check again to see if your interviewer is ready."
      : "Reviewing your resume and role details. Your call will start automatically."
    : "Setting up your live voice connection.";

  return (
    <div className="dashboard-font flex min-h-dvh flex-col bg-background text-foreground">
      {/* Minimal call header — matches CallStageCanvas 1:1 */}
      <header className="flex h-14 items-center justify-between gap-4 border-b border-separator px-4 sm:px-6">
        <div className="min-w-0">
          <h1 className="truncate text-sm font-semibold tracking-tight text-foreground sm:text-base">
            {roleTitle}
          </h1>
          {companyName ? (
            <p className="truncate text-xs text-muted">{companyName}</p>
          ) : null}
        </div>

        <div className="flex shrink-0 items-center gap-4">
          <span className="inline-flex items-center gap-2 text-xs font-medium text-foreground">
            <span
              aria-hidden="true"
              className="size-2 rounded-full bg-muted"
            />
            {isPreparing ? "Preparing…" : "Connecting…"}
          </span>
          <span
            aria-label="Elapsed interview time"
            className="text-sm font-medium tabular-nums text-muted"
          >
            00:00
          </span>
        </div>
      </header>

      {isPreparing && pollingTimedOut ? (
        <div className="border-b border-separator bg-background px-4 py-3">
          <div className="mx-auto max-w-3xl">
            <Alert status="warning" role="status">
              <Alert.Indicator />
              <Alert.Content className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <Alert.Title>
                    Preparation is taking longer than expected
                  </Alert.Title>
                  <Alert.Description>
                    Auto-refresh paused after 3 minutes. Check status to keep
                    waiting.
                  </Alert.Description>
                </div>
                <Button
                  size="sm"
                  variant="secondary"
                  className="shrink-0"
                  onPress={onCheckStatus}
                >
                  Check status now
                </Button>
              </Alert.Content>
            </Alert>
          </div>
        </div>
      ) : null}

      {/* Main studio voice stage — matches CallStageCanvas 1:1 */}
      <div className="flex flex-1 flex-col items-center justify-center px-4 py-10 sm:px-8">
        <section
          aria-label="AI Interviewer"
          className="flex w-full max-w-md flex-col items-center text-center"
        >
          <div className="flex size-20 items-center justify-center rounded-full border border-separator bg-background sm:size-24">
            <svg
              aria-hidden="true"
              viewBox="0 0 24 26"
              fill="none"
              className="h-9 w-auto"
            >
              <path
                d="M7.5 15.5 5.5 24M17.5 16l2.2 8"
                stroke="currentColor"
                strokeWidth="1.9"
                strokeLinecap="round"
              />
              <path
                d="M5.6 3.5c.2 4.4.4 7.2 1.2 9 .6 1.3 1.7 1.7 3.2 1.7h8.5"
                stroke="var(--tomato)"
                strokeWidth="4.6"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </div>

          <p className="mt-5 text-base font-semibold tracking-tight text-foreground sm:text-lg">
            Caliber AI Interviewer
          </p>
          <p
            className="mt-1 text-sm font-medium text-foreground"
            role="status"
            aria-live="polite"
          >
            {statusHeadline}
          </p>
          <p className="mt-1.5 max-w-sm text-xs leading-relaxed text-muted">
            {statusDetail}
          </p>

          <div
            className="mt-8 flex h-16 w-full max-w-xs items-center justify-center"
            aria-hidden="true"
          >
            <div className="flex h-14 items-center gap-2">
              {[28, 44, 62, 48, 62, 44, 28].map((pct, idx) => (
                <span
                  key={idx}
                  className="w-2 animate-pulse rounded-full bg-surface-tertiary motion-reduce:animate-none"
                  style={{
                    height: `${pct}%`,
                    minHeight: "10px",
                    animationDelay: `${idx * 90}ms`,
                  }}
                />
              ))}
            </div>
          </div>
        </section>

        {/* Quiet candidate microphone indicator */}
        <section
          aria-label="Your microphone status"
          className="mt-12 flex w-full max-w-sm items-center justify-between gap-3 border-t border-separator pt-4"
        >
          <div className="flex min-w-0 items-center gap-2.5">
            <div className="flex size-8 shrink-0 items-center justify-center rounded-full bg-surface-secondary text-xs font-medium text-foreground">
              {initials}
            </div>
            <div className="min-w-0">
              <p className="truncate text-sm font-medium text-foreground">
                {candidateName || "You"}
              </p>
              <p className="text-xs text-muted">Microphone ready</p>
            </div>
          </div>

          <span className="shrink-0 text-xs font-medium text-muted">
            Waiting
          </span>
        </section>
      </div>

      {/* Matching bottom control dock */}
      <footer className="border-t border-separator bg-background px-4 py-3.5">
        <div className="mx-auto flex w-full max-w-2xl items-center justify-center">
          <Button variant="secondary" onPress={onCancel} className="font-medium">
            Back to lobby
          </Button>
        </div>
      </footer>
    </div>
  );
}
