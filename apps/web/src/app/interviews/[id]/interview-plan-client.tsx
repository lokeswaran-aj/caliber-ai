"use client";

import { ConfirmDeleteButton } from "@/components/intake/confirm-delete-button";
import { StatusChip } from "@/components/intake/status-chip";
import { EnteringRoomStage } from "@/components/interview-room/entering-room-stage";
import { InterviewCompleteView } from "@/components/interview-room/interview-complete-view";
import { LiveInterviewStage } from "@/components/interview-room/live-interview-stage";
import { PreCallLobby } from "@/components/interview-room/pre-call-lobby";
import {
  CheckingOrWrappingView,
  DuplicateTabView,
  PlanFailedView,
  StandardPageShell,
  StartFailedView,
} from "@/components/interview-room/room-status-views";
import { useInterviewRoomSession } from "@/hooks/use-interview-room-session";
import { getApiErrorMessage } from "@/lib/api-client";
import { Alert, Skeleton } from "@heroui/react";
import Link from "next/link";

export interface InterviewPlanClientProps {
  interviewId: string;
  userEmail: string;
  userName: string;
}

export function InterviewPlanClient({
  interviewId,
  userEmail,
  userName,
}: InterviewPlanClientProps) {
  const session = useInterviewRoomSession(interviewId);
  const { query, interview, uiPhase, liveSession } = session;

  // Full-viewport interview screen while background plan finishes or room connects.
  if (uiPhase === "entering_room" && interview) {
    return (
      <EnteringRoomStage
        roleTitle={interview.role_title}
        companyName={interview.company_name}
        candidateName={userName}
        isPreparing={session.isPreparingInterview}
        pollingTimedOut={query.pollingTimedOut}
        onCheckStatus={() => void query.resetAndRefetch()}
        onCancel={session.cancelEnteringRoom}
      />
    );
  }

  // Full-viewport Live Call stage — zero stray navbar links.
  if (uiPhase === "live" && liveSession && interview) {
    return (
      <LiveInterviewStage
        key={liveSession.attemptKey}
        serverUrl={liveSession.join.server_url}
        participantToken={liveSession.join.participant_token}
        roleTitle={interview.role_title}
        companyName={interview.company_name}
        candidateName={userName}
        startedAtMs={liveSession.startedAtMs}
        initialDevices={liveSession.devices}
        isEnding={session.endMutation.isPending}
        isRetrying={session.isRetryingStartup}
        onConfirmEnd={session.handleConfirmEnd}
        onRetryStartup={() => void session.handleRetryStartup()}
        onCancelStartup={() => void session.handleCancelStartup()}
        onRoomDisconnected={(reason) =>
          void session.handleRoomDisconnected(liveSession.attemptKey, reason)
        }
      />
    );
  }

  if (query.isPending && !interview) {
    return (
      <StandardPageShell userEmail={userEmail} userName={userName}>
        <div
          className="space-y-6"
          role="status"
          aria-busy="true"
          aria-label="Loading interview room"
        >
          <div className="space-y-2">
            <Skeleton className="h-4 w-32 rounded-md" />
            <Skeleton className="h-7 w-72 rounded-md" />
            <Skeleton className="h-4 w-48 rounded-md" />
          </div>
          <div className="grid grid-cols-1 gap-8 border-t border-separator pt-6 lg:grid-cols-12">
            <div className="space-y-4 lg:col-span-7">
              <Skeleton className="h-24 w-full rounded-lg" />
              <Skeleton className="h-12 w-full rounded-lg" />
            </div>
            <div className="space-y-4 lg:col-span-5">
              <Skeleton className="h-36 w-full rounded-lg" />
              <Skeleton className="h-10 w-full rounded-lg" />
            </div>
          </div>
        </div>
      </StandardPageShell>
    );
  }

  if ((query.isError && !interview) || !interview) {
    return (
      <StandardPageShell userEmail={userEmail} userName={userName}>
        <div className="max-w-xl space-y-4">
          <Alert status="danger" role="alert">
            <Alert.Indicator />
            <Alert.Content>
              <Alert.Title>Could not load interview</Alert.Title>
              <Alert.Description>
                {getApiErrorMessage(query.error)}
              </Alert.Description>
            </Alert.Content>
          </Alert>
          <Link
            href="/dashboard"
            className="keyboard-focus text-link inline-block rounded-sm text-sm font-medium text-muted hover:text-foreground"
          >
            Back to dashboard
          </Link>
        </div>
      </StandardPageShell>
    );
  }

  const canRetryPlan =
    interview.status === "failed" &&
    Boolean(interview.resume_id && interview.job_description_id);
  const canDelete = interview.status !== "in_progress";

  const renderMainBody = () => {
    if (uiPhase === "checking_disconnect" || uiPhase === "wrapping_up") {
      return <CheckingOrWrappingView mode={uiPhase} />;
    }
    if (uiPhase === "duplicate_tab") {
      return (
        <DuplicateTabView
          onCheckStatus={() => {
            session.setUiPhase("idle");
            void session.refreshInterviewFresh();
          }}
        />
      );
    }
    if (uiPhase === "start_failed") {
      return (
        <StartFailedView
          onReturnToLobby={() => {
            session.setJoinError(null);
            session.setUiPhase("idle");
          }}
        />
      );
    }
    if (interview.status === "failed") {
      return (
        <PlanFailedView
          errorMessage={interview.error_message}
          canRetry={canRetryPlan}
          isRetrying={session.retryPlanMutation.isPending}
          onRetry={() => {
            session.setActionError(null);
            session.retryPlanMutation.mutate();
          }}
        />
      );
    }
    if (interview.status === "completed") {
      return <InterviewCompleteView interview={interview} />;
    }
    return (
      <PreCallLobby
        interview={interview}
        joinError={session.joinError}
        onJoin={({ devices }) => session.enterRoom(devices)}
      />
    );
  };

  return (
    <StandardPageShell userEmail={userEmail} userName={userName}>
      <div className="space-y-6">
        <header className="space-y-2 border-b border-separator pb-6">
          <Link
            href="/dashboard"
            className="keyboard-focus -ml-1 inline-flex min-h-9 items-center gap-1 rounded-md px-1 text-sm text-muted transition-colors hover:text-foreground"
          >
            <svg
              aria-hidden="true"
              viewBox="0 0 16 16"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.75"
              className="size-4"
            >
              <path
                d="M10 3.5L5.5 8L10 12.5"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
            Back to dashboard
          </Link>

          <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
            <div className="min-w-0">
              <h1 className="text-xl font-semibold tracking-tight text-foreground sm:text-2xl">
                {interview.role_title}
              </h1>
              <p className="mt-1 text-sm text-muted">
                {[
                  interview.company_name,
                  `${interview.target_duration_min} min voice interview`,
                ]
                  .filter(Boolean)
                  .join(", ")}
              </p>
            </div>

            <div className="flex shrink-0 flex-wrap items-center gap-2">
              {interview.status !== "ready" && !session.isPreparingInterview ? (
                <StatusChip status={interview.status} size="md" />
              ) : null}
              {canDelete ? (
                <ConfirmDeleteButton
                  itemName={interview.role_title}
                  itemKind="interview"
                  isPending={session.deleteMutation.isPending}
                  isDisabled={session.deleteMutation.isPending}
                  onConfirm={() => session.deleteMutation.mutate()}
                />
              ) : null}
            </div>
          </div>
        </header>

        {session.actionError ? (
          <Alert status="danger" role="alert">
            <Alert.Indicator />
            <Alert.Content>
              <Alert.Title>Something went wrong</Alert.Title>
              <Alert.Description>{session.actionError}</Alert.Description>
            </Alert.Content>
          </Alert>
        ) : null}

        {renderMainBody()}
      </div>
    </StandardPageShell>
  );
}
