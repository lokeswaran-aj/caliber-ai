"use client";

import { SignOutButton } from "@/app/dashboard/sign-out-button";
import { BrandMark } from "@/components/brand-mark";
import type { InterviewDetail } from "@/lib/intake-api";
import { Alert, Button, Card, Spinner } from "@heroui/react";
import Link from "next/link";

export function StandardPageShell({
  userEmail,
  children,
}: {
  userEmail: string;
  children: React.ReactNode;
}) {
  return (
    <div className="flex min-h-screen flex-col bg-background">
      <header className="sticky top-0 z-10 border-b border-separator bg-surface/90 backdrop-blur-sm">
        <div className="mx-auto flex w-full max-w-5xl items-center justify-between gap-4 px-4 py-3.5 sm:px-6">
          <div className="flex items-center gap-4">
            <BrandMark href="/dashboard" />
            <Link
              href="/dashboard"
              className="text-sm text-muted transition-colors hover:text-foreground"
            >
              Dashboard
            </Link>
            <Link
              href="/interviews/new"
              className="text-sm text-muted transition-colors hover:text-foreground"
            >
              New Interview
            </Link>
          </div>
          <div className="flex items-center gap-3">
            <span className="hidden text-sm text-muted sm:inline">
              {userEmail}
            </span>
            <SignOutButton />
          </div>
        </div>
      </header>

      <main className="mx-auto flex w-full max-w-5xl flex-1 flex-col gap-6 px-4 py-8 sm:px-6 sm:py-10">
        {children}
      </main>
    </div>
  );
}

export function CheckingOrWrappingView({
  mode,
}: {
  mode: "checking_disconnect" | "wrapping_up";
}) {
  return (
    <Card className="mx-auto w-full max-w-xl">
      <Card.Content className="space-y-4 py-10 text-center">
        <div className="mx-auto flex size-12 items-center justify-center rounded-full bg-accent/10 text-accent">
          <Spinner size="md" color="current" />
        </div>
        <div className="space-y-1">
          <h2 className="text-lg font-semibold text-foreground">
            {mode === "wrapping_up"
              ? "Wrapping up your interview..."
              : "Checking interview status..."}
          </h2>
          <p className="mx-auto max-w-md text-sm text-muted">
            Confirming room closure and updating your interview status.
          </p>
        </div>
      </Card.Content>
    </Card>
  );
}

export function DuplicateTabView({
  onCheckStatus,
}: {
  onCheckStatus: () => void;
}) {
  return (
    <Card className="mx-auto w-full max-w-xl">
      <Card.Header>
        <Card.Title>Interview Open in Another Tab</Card.Title>
        <Card.Description>
          This session disconnected here because you joined the same interview
          from another tab or browser window.
        </Card.Description>
      </Card.Header>
      <Card.Content className="flex flex-wrap items-center gap-3">
        <Button variant="primary" onPress={onCheckStatus}>
          Check Status / Rejoin Here
        </Button>
        <Link
          href="/dashboard"
          className="text-sm font-medium text-muted underline-offset-4 hover:text-foreground hover:underline"
        >
          Back to Dashboard
        </Link>
      </Card.Content>
    </Card>
  );
}

export function StartFailedView({
  onReturnToLobby,
}: {
  onReturnToLobby: () => void;
}) {
  return (
    <Card className="mx-auto w-full max-w-xl">
      <Card.Header>
        <Card.Title>Couldn&apos;t Start the Interview</Card.Title>
        <Card.Description>
          The voice interviewer didn&apos;t connect in time or the room closed
          before starting. Your interview is still ready and has not been used
          up.
        </Card.Description>
      </Card.Header>
      <Card.Content className="flex flex-wrap items-center gap-3">
        <Button variant="primary" onPress={onReturnToLobby}>
          Return to Lobby &amp; Try Again
        </Button>
        <Link
          href="/dashboard"
          className="text-sm font-medium text-muted underline-offset-4 hover:text-foreground hover:underline"
        >
          Back to Dashboard
        </Link>
      </Card.Content>
    </Card>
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
    <Card>
      <Card.Content className="space-y-4 py-8 text-center">
        <div className="mx-auto flex size-12 items-center justify-center rounded-full bg-accent/10 text-accent">
          <Spinner size="md" color="current" />
        </div>
        <div className="space-y-1">
          <h2 className="text-lg font-semibold text-foreground">
            {pollingTimedOut
              ? "Preparation is taking longer than expected"
              : status === "queued"
                ? "Queued to prepare your interview..."
                : "Preparing your personalized interviewer..."}
          </h2>
          <p className="mx-auto max-w-md text-sm text-muted">
            {pollingTimedOut
              ? "Auto-refresh paused after 3 minutes. Click below to check if your room is ready."
              : "Your AI interviewer is reviewing your resume and the role requirements so every question is tailored to your background."}
          </p>
        </div>
        {pollingTimedOut ? (
          <div>
            <Button size="sm" variant="secondary" onPress={onRefetch}>
              Check status now
            </Button>
          </div>
        ) : null}
      </Card.Content>
    </Card>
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
    <Card>
      <Card.Content className="space-y-4 py-6">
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
                  {isPending ? <Spinner color="current" size="sm" /> : null}
                  {isPending ? "Retrying..." : "Retry Preparation"}
                </>
              )}
            </Button>
          ) : null}
          <Link
            href="/interviews/new"
            className="text-sm font-medium text-muted underline-offset-4 hover:text-foreground hover:underline"
          >
            Choose a different Resume or Job Description &rarr;
          </Link>
        </div>
      </Card.Content>
    </Card>
  );
}
