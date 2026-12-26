"use client";

import { AppShell } from "@/components/app-shell";
import { InlineSpinner } from "@/components/inline-spinner";
import type { InterviewDetail } from "@/lib/intake-api";
import { Alert, Button } from "@heroui/react";
import Link from "next/link";

export function StandardPageShell({
  userEmail,
  userName,
  children,
}: {
  userEmail: string;
  userName?: string;
  children: React.ReactNode;
}) {
  return (
    <AppShell user={{ name: userName || userEmail, email: userEmail }}>
      {children}
    </AppShell>
  );
}

export function CheckingOrWrappingView({
  mode,
}: {
  mode: "checking_disconnect" | "wrapping_up";
}) {
  return (
    <div role="status" className="max-w-xl space-y-3 py-6">
      <InlineSpinner className="size-5 text-foreground" />
      <h2 className="text-lg font-semibold tracking-tight text-foreground">
        {mode === "wrapping_up"
          ? "Wrapping up your interview…"
          : "Checking interview status…"}
      </h2>
      <p className="text-sm text-muted">
        Confirming room closure and updating your interview status.
      </p>
    </div>
  );
}

export function DuplicateTabView({
  onCheckStatus,
}: {
  onCheckStatus: () => void;
}) {
  return (
    <div className="max-w-xl space-y-4 py-4">
      <div className="space-y-1.5">
        <h2 className="text-lg font-semibold tracking-tight text-foreground">
          Interview open in another tab
        </h2>
        <p className="text-sm leading-relaxed text-muted">
          This session disconnected here because you joined the same interview
          from another tab or browser window.
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-4 pt-1">
        <Button variant="primary" size="md" onPress={onCheckStatus}>
          Check status and rejoin here
        </Button>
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

export function StartFailedView({
  onReturnToLobby,
}: {
  onReturnToLobby: () => void;
}) {
  return (
    <div className="max-w-xl space-y-4 py-4">
      <div className="space-y-1.5">
        <h2 className="text-lg font-semibold tracking-tight text-foreground">
          Couldn’t start the interview
        </h2>
        <p className="text-sm leading-relaxed text-muted">
          The voice interviewer didn’t connect in time or the room closed before
          starting. Your interview is still ready and has not been used up.
        </p>
      </div>
      <div className="flex flex-wrap items-center gap-4 pt-1">
        <Button variant="primary" size="md" onPress={onReturnToLobby}>
          Return to lobby and try again
        </Button>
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

export function PreparingView({
  status,
  pollingTimedOut,
  onRefetch,
}: {
  status: InterviewDetail["status"];
  pollingTimedOut: boolean;
  onRefetch: () => void;
}) {
  return (
    <div role="status" className="max-w-xl space-y-3 py-6">
      <InlineSpinner className="size-5 text-foreground" />
      <h2 className="text-lg font-semibold tracking-tight text-foreground">
        {pollingTimedOut
          ? "Preparation is taking longer than expected"
          : status === "queued"
            ? "Queued to prepare your interview…"
            : "Preparing your personalized interviewer…"}
      </h2>
      <p className="text-sm leading-relaxed text-muted">
        {pollingTimedOut
          ? "Auto-refresh paused after 3 minutes. Check again to see if your room is ready."
          : "Caliber is reviewing your resume and the role requirements so every question is tailored to your background. This page updates by itself."}
      </p>
      {pollingTimedOut ? (
        <div className="pt-2">
          <Button size="sm" variant="secondary" onPress={onRefetch}>
            Check status now
          </Button>
        </div>
      ) : null}
    </div>
  );
}

export function PlanFailedView({
  errorMessage,
  canRetry,
  isRetrying,
  onRetry,
}: {
  errorMessage: string | null;
  canRetry: boolean;
  isRetrying: boolean;
  onRetry: () => void;
}) {
  return (
    <div className="max-w-xl space-y-4">
      <Alert status="danger" role="alert">
        <Alert.Indicator />
        <Alert.Content>
          <Alert.Title>Interview preparation failed</Alert.Title>
          <Alert.Description>
            {errorMessage ??
              "We couldn't prepare your interview right now. Please try again."}
          </Alert.Description>
        </Alert.Content>
      </Alert>
      <div className="flex flex-wrap items-center gap-4">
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
                {isPending ? "Retrying…" : "Retry preparation"}
              </>
            )}
          </Button>
        ) : null}
        <Link
          href="/interviews/new/resume"
          className="keyboard-focus text-link rounded-sm text-sm font-medium text-muted hover:text-foreground"
        >
          Choose a different resume or job description
        </Link>
      </div>
    </div>
  );
}
