"use client";

import { ConfirmDeleteButton } from "@/components/intake/confirm-delete-button";
import { StatusChip } from "@/components/intake/status-chip";
import { InterviewCompleteView } from "@/components/interview-room/interview-complete-view";
import { LiveInterviewStage } from "@/components/interview-room/live-interview-stage";
import { PreCallLobby } from "@/components/interview-room/pre-call-lobby";
import {
  CheckingOrWrappingView,
  DuplicateTabView,
  PlanFailedView,
  PreparingView,
  StandardPageShell,
  StartFailedView,
} from "@/components/interview-room/room-status-views";
import { useInterviewRoomSession } from "@/hooks/use-interview-room-session";
import { getApiErrorMessage } from "@/lib/api-client";
import { isInProgressStatus } from "@/lib/intake-api";
import { Alert, Separator, Skeleton } from "@heroui/react";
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
      <StandardPageShell userEmail={userEmail}>
        <div className="space-y-4" role="status" aria-busy="true">
          <Skeleton className="h-10 w-2/3 rounded-lg" />
          <Skeleton className="h-32 w-full rounded-xl" />
          <Skeleton className="h-44 w-full rounded-xl" />
        </div>
      </StandardPageShell>
    );
  }

  if ((query.isError && !interview) || !interview) {
    return (
      <StandardPageShell userEmail={userEmail}>
        <div className="space-y-4">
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
            className="inline-block text-sm font-medium text-muted underline-offset-4 hover:text-foreground hover:underline"
          >
            &larr; Back to Dashboard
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
    if (isInProgressStatus(interview.status)) {
      return (
        <PreparingView
          status={interview.status}
          pollingTimedOut={query.pollingTimedOut}
          onRefetch={() => void query.refetch()}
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
        isJoining={session.joinMutation.isPending}
        joinError={session.joinError}
        onJoin={(params) => {
          session.setJoinError(null);
          session.joinMutation.mutate(params);
        }}
      />
    );
  };

  return (
    <StandardPageShell userEmail={userEmail}>
      <div className="space-y-6">
        <section className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <p className="text-xs font-medium uppercase tracking-widest text-muted">
              Mock Interview
            </p>
            <h1 className="mt-1 text-2xl font-semibold tracking-tight text-foreground sm:text-3xl">
              {interview.role_title}
            </h1>
            <p className="mt-1 text-sm text-muted">
              {[
                interview.company_name,
                `${interview.target_duration_min} min voice interview`,
              ]
                .filter(Boolean)
                .join(" · ")}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <StatusChip status={interview.status} size="md" />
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
        </section>

        <Separator />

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
