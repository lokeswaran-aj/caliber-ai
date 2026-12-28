"use client";

import { ConfirmDeleteButton } from "@/components/intake/confirm-delete-button";
import { StatusChip } from "@/components/intake/status-chip";
import { InlineSpinner } from "@/components/inline-spinner";
import { getVerdictMeta } from "@/components/report/report-helpers";
import { getApiErrorMessage } from "@/lib/api-client";
import {
  deleteInterview,
  getListPollInterval,
  intakeQueryKeys,
  type InterviewSummary,
  isReportPendingStatus,
  listInterviews,
  retakeInterview,
} from "@/lib/intake-api";
import { Alert, Button, Chip, Skeleton } from "@heroui/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

const DATE_FORMATTER = new Intl.DateTimeFormat("en-US", {
  month: "short",
  day: "numeric",
});

function formatShortDate(iso: string): string | null {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return null;
  }
  return DATE_FORMATTER.format(date);
}

function getInterviewActionLabel(status: string): string {
  switch (status) {
    case "ready":
      return "Start interview";
    case "in_progress":
      return "Rejoin";
    case "completed":
      return "View report";
    default:
      return "View status";
  }
}

function CompletedReportBadge({
  interview,
}: {
  interview: InterviewSummary;
}) {
  if (
    interview.report_status === "ready" &&
    interview.overall_score !== null
  ) {
    const verdict = getVerdictMeta(interview.verdict);
    return (
      <Chip color={verdict.chipColor} variant="soft" size="sm">
        <Chip.Label className="tabular-nums">
          {interview.overall_score}/100 · {verdict.label}
        </Chip.Label>
      </Chip>
    );
  }
  if (isReportPendingStatus(interview.report_status)) {
    return (
      <Chip color="accent" variant="soft" size="sm">
        <InlineSpinner className="size-3" />
        <Chip.Label>Evaluating…</Chip.Label>
      </Chip>
    );
  }
  if (interview.report_status === "too_short") {
    return (
      <Chip color="default" variant="soft" size="sm">
        <Chip.Label>Too short</Chip.Label>
      </Chip>
    );
  }
  if (interview.report_status === "failed") {
    return (
      <Chip color="danger" variant="soft" size="sm">
        <Chip.Label>Report failed</Chip.Label>
      </Chip>
    );
  }
  return <StatusChip status={interview.status} />;
}

export function RecentInterviewsCard() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [retakeError, setRetakeError] = useState<string | null>(null);

  const interviewsQuery = useQuery({
    queryKey: intakeQueryKeys.interviews(),
    queryFn: ({ signal }) => listInterviews(signal),
    refetchInterval: getListPollInterval,
  });

  const retakeMutation = useMutation({
    mutationFn: async (interviewId: string) => {
      setRetakeError(null);
      return retakeInterview(interviewId);
    },
    onSuccess: (created) => {
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.interviews(),
      });
      router.push(`/interviews/${created.id}`);
    },
    onError: (err) => {
      setRetakeError(getApiErrorMessage(err));
    },
  });

  const deleteMutation = useMutation({
    mutationFn: async (interviewId: string) => {
      setDeleteError(null);
      await deleteInterview(interviewId);
      return interviewId;
    },
    onSuccess: (deletedId) => {
      queryClient.removeQueries({
        queryKey: intakeQueryKeys.interview(deletedId),
      });
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.interviews(),
      });
    },
    onError: (err) => {
      setDeleteError(getApiErrorMessage(err));
    },
  });

  const interviews: InterviewSummary[] = interviewsQuery.data ?? [];
  const deletingId = deleteMutation.isPending
    ? (deleteMutation.variables ?? null)
    : null;
  const retakingId = retakeMutation.isPending
    ? (retakeMutation.variables ?? null)
    : null;

  return (
    <section aria-labelledby="recent-interviews-heading" className="space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h2
            id="recent-interviews-heading"
            className="text-base font-semibold tracking-tight"
          >
            Recent interviews
          </h2>
          <p className="mt-0.5 text-sm text-muted">
            Start ready voice interviews, rejoin active sessions, or review
            completed runs.
          </p>
        </div>
        {interviews.length > 0 ? (
          <span className="text-xs tabular-nums text-muted">
            {interviews.length}{" "}
            {interviews.length === 1 ? "interview" : "interviews"}
          </span>
        ) : null}
      </div>

      {deleteError ? (
        <Alert status="danger" role="alert">
          <Alert.Indicator />
          <Alert.Content>
            <Alert.Title>Could not delete the interview</Alert.Title>
            <Alert.Description>{deleteError}</Alert.Description>
          </Alert.Content>
        </Alert>
      ) : null}

      {retakeError ? (
        <Alert status="danger" role="alert">
          <Alert.Indicator />
          <Alert.Content>
            <Alert.Title>Could not start retake round</Alert.Title>
            <Alert.Description>{retakeError}</Alert.Description>
          </Alert.Content>
        </Alert>
      ) : null}

      {interviewsQuery.isError && interviews.length === 0 ? (
        <Alert status="danger" role="alert">
          <Alert.Indicator />
          <Alert.Content>
            <Alert.Title>Could not load your interviews</Alert.Title>
            <Alert.Description>
              {getApiErrorMessage(interviewsQuery.error)}
            </Alert.Description>
            <Button
              size="sm"
              variant="secondary"
              className="mt-2.5"
              onPress={() => void interviewsQuery.refetch()}
            >
              Try again
            </Button>
          </Alert.Content>
        </Alert>
      ) : interviewsQuery.isPending ? (
        <div
          role="status"
          aria-busy="true"
          aria-label="Loading your interviews"
          className="border-y border-separator py-3"
        >
          <Skeleton className="h-10 w-full rounded-md" />
        </div>
      ) : (
        <>
          {interviewsQuery.isError ? (
            <Alert status="warning" role="status">
              <Alert.Indicator />
              <Alert.Content>
                <Alert.Title>Could not refresh your interviews</Alert.Title>
                <Alert.Description>
                  These are the ones we loaded earlier.{" "}
                  {getApiErrorMessage(interviewsQuery.error)}
                </Alert.Description>
                <Button
                  size="sm"
                  variant="secondary"
                  className="mt-2.5"
                  onPress={() => void interviewsQuery.refetch()}
                >
                  Try again
                </Button>
              </Alert.Content>
            </Alert>
          ) : null}

          {interviews.length === 0 ? (
            <p className="border-t border-separator py-6 text-sm text-muted">
              No interviews yet. Start a new interview above to prepare your
              first voice round.
            </p>
          ) : (
            <div>
              <div
                aria-hidden="true"
                className="hidden items-center gap-4 border-b border-separator pb-2 text-xs font-medium text-muted sm:grid sm:grid-cols-[minmax(0,1fr)_5rem_5.5rem_13.5rem]"
              >
                <span>Role</span>
                <span>Length</span>
                <span>Created</span>
                <span className="text-right">Actions</span>
              </div>

              <ul className="divide-y divide-separator border-b border-separator">
                {interviews.map((interview) => {
                  const createdLabel = formatShortDate(interview.created_at);
                  const rowHref =
                    interview.status === "completed"
                      ? `/interviews/${interview.id}/report`
                      : `/interviews/${interview.id}`;
                  const canQuickRetake =
                    interview.status === "completed" &&
                    Boolean(interview.resume_id && interview.job_description_id);

                  return (
                    <li
                      key={interview.id}
                      className="grid grid-cols-1 items-center gap-2 py-3 transition-colors hover:bg-surface-secondary/40 sm:grid-cols-[minmax(0,1fr)_5rem_5.5rem_13.5rem] sm:gap-4"
                    >
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <Link
                            href={rowHref}
                            className="keyboard-focus truncate rounded-sm text-sm font-medium text-foreground hover:underline"
                          >
                            {interview.role_title}
                          </Link>
                          {interview.round_number > 1 ? (
                            <span className="inline-flex items-center rounded bg-from-memory px-1.5 py-0.5 font-mono text-[10px] font-medium text-from-memory-ink">
                              Round {interview.round_number}
                            </span>
                          ) : null}
                          {interview.status === "completed" ? (
                            <CompletedReportBadge interview={interview} />
                          ) : interview.status !== "ready" ? (
                            <StatusChip status={interview.status} />
                          ) : null}
                        </div>
                        {interview.company_name ? (
                          <p className="truncate text-xs text-muted">
                            {interview.company_name}
                          </p>
                        ) : null}
                      </div>

                      <div className="flex items-center gap-3 text-xs text-muted sm:text-sm sm:text-foreground">
                        <span className="tabular-nums">
                          {interview.target_duration_min} min
                        </span>
                        {createdLabel ? (
                          <span className="sm:hidden">{createdLabel}</span>
                        ) : null}
                      </div>

                      <div className="hidden text-xs tabular-nums text-muted sm:block">
                        {createdLabel ?? "—"}
                      </div>

                      <div className="flex shrink-0 items-center gap-3 whitespace-nowrap sm:justify-end">
                        <Link
                          href={rowHref}
                          className="keyboard-focus text-link rounded-sm text-sm font-medium text-foreground"
                        >
                          {getInterviewActionLabel(interview.status)}
                        </Link>
                        {canQuickRetake ? (
                          <button
                            type="button"
                            disabled={retakingId !== null || deletingId !== null}
                            onClick={() => retakeMutation.mutate(interview.id)}
                            className="keyboard-focus text-link rounded-sm text-sm font-medium text-muted hover:text-foreground disabled:opacity-50"
                          >
                            {retakingId === interview.id
                              ? "Retaking…"
                              : "Retake"}
                          </button>
                        ) : null}
                        {interview.status !== "in_progress" ? (
                          <ConfirmDeleteButton
                            itemName={interview.role_title}
                            itemKind="interview"
                            isPending={deletingId === interview.id}
                            isDisabled={
                              deletingId !== null || retakingId !== null
                            }
                            onConfirm={() =>
                              deleteMutation.mutate(interview.id)
                            }
                          />
                        ) : null}
                      </div>
                    </li>
                  );
                })}
              </ul>
            </div>
          )}
        </>
      )}
    </section>
  );
}
