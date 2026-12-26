"use client";

import { ConfirmDeleteButton } from "@/components/intake/confirm-delete-button";
import { StatusChip } from "@/components/intake/status-chip";
import { getApiErrorMessage } from "@/lib/api-client";
import {
  deleteInterview,
  getListPollInterval,
  intakeQueryKeys,
  listInterviews,
} from "@/lib/intake-api";
import { Alert, Card, Skeleton } from "@heroui/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

function getInterviewActionLabel(status: string): string {
  switch (status) {
    case "ready":
      return "Start Interview";
    case "in_progress":
      return "Rejoin";
    case "completed":
      return "View Summary";
    default:
      return "View Status";
  }
}

export function RecentInterviewsCard() {
  const queryClient = useQueryClient();
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const interviewsQuery = useQuery({
    queryKey: intakeQueryKeys.interviews(),
    queryFn: ({ signal }) => listInterviews(signal),
    refetchInterval: getListPollInterval,
  });

  const deleteMutation = useMutation({
    mutationFn: async (interviewId: string) => {
      setDeletingId(interviewId);
      setDeleteError(null);
      await deleteInterview(interviewId);
      return interviewId;
    },
    onSuccess: (deletedId) => {
      setDeletingId(null);
      queryClient.removeQueries({
        queryKey: intakeQueryKeys.interview(deletedId),
      });
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.interviews(),
      });
    },
    onError: (err) => {
      setDeletingId(null);
      setDeleteError(getApiErrorMessage(err));
    },
  });

  const interviews = interviewsQuery.data ?? [];

  return (
    <Card>
      <Card.Header className="flex-row flex-wrap items-center justify-between gap-3">
        <div>
          <Card.Title>Recent Interviews</Card.Title>
          <Card.Description>
            Launch ready voice interviews, rejoin active sessions, or review
            completed runs
          </Card.Description>
        </div>
        <Link
          href="/interviews/new"
          className="inline-flex h-9 items-center justify-center rounded-full bg-accent px-4 text-sm font-medium text-accent-foreground transition-opacity hover:opacity-90"
        >
          + New Mock Interview
        </Link>
      </Card.Header>

      <Card.Content className="space-y-3">
        {deleteError ? (
          <Alert status="danger" role="alert">
            <Alert.Indicator />
            <Alert.Content>
              <Alert.Title>Could not delete interview</Alert.Title>
              <Alert.Description>{deleteError}</Alert.Description>
            </Alert.Content>
          </Alert>
        ) : null}

        {interviewsQuery.isPending && interviews.length === 0 ? (
          <div className="space-y-2.5" role="status" aria-busy="true">
            <Skeleton className="h-16 w-full rounded-xl" />
            <Skeleton className="h-16 w-full rounded-xl" />
          </div>
        ) : interviewsQuery.isError && interviews.length === 0 ? (
          <Alert status="danger" role="alert">
            <Alert.Indicator />
            <Alert.Content>
              <Alert.Title>Could not load recent interviews</Alert.Title>
              <Alert.Description>
                {getApiErrorMessage(interviewsQuery.error)}
              </Alert.Description>
            </Alert.Content>
          </Alert>
        ) : interviews.length === 0 ? (
          <div className="rounded-xl border border-dashed border-separator px-4 py-8 text-center">
            <p className="text-sm font-medium text-foreground">
              No mock interviews yet
            </p>
            <p className="mt-1 text-xs text-muted">
              Upload your resume and a target job description — or try a
              one-click demo preset — to start your first tailored AI voice
              interview.
            </p>
            <div className="mt-4">
              <Link
                href="/interviews/new"
                className="inline-flex h-9 items-center justify-center rounded-full bg-surface-secondary px-4 text-sm font-medium text-foreground transition-colors hover:bg-separator"
              >
                Start Your First Mock Interview &rarr;
              </Link>
            </div>
          </div>
        ) : (
          <div className="space-y-2.5">
            {interviewsQuery.isError ? (
              <Alert status="warning" role="status">
                <Alert.Indicator />
                <Alert.Content>
                  <Alert.Title>Could not refresh interviews</Alert.Title>
                  <Alert.Description>
                    Showing previously loaded plans.{" "}
                    {getApiErrorMessage(interviewsQuery.error)}
                  </Alert.Description>
                </Alert.Content>
              </Alert>
            ) : null}

            <ul className="space-y-2.5">
              {interviews.map((iv) => (
                <li
                  key={iv.id}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-separator bg-surface p-3.5 transition-colors hover:bg-surface-secondary/50"
                >
                  <Link
                    href={`/interviews/${iv.id}`}
                    className="flex min-w-0 flex-1 flex-col rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                  >
                    <span className="truncate text-sm font-semibold text-foreground">
                      {iv.role_title}
                    </span>
                    <span className="mt-0.5 truncate text-xs text-muted">
                      {[iv.company_name, `${iv.target_duration_min} min`]
                        .filter(Boolean)
                        .join(" · ")}
                    </span>
                  </Link>

                  <div className="flex items-center gap-2">
                    <StatusChip status={iv.status} size="sm" />
                    <Link
                      href={`/interviews/${iv.id}`}
                      className="rounded-full px-3 py-1 text-xs font-medium text-foreground underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                    >
                      {getInterviewActionLabel(iv.status)}
                    </Link>
                    {iv.status !== "in_progress" ? (
                      <ConfirmDeleteButton
                        itemName={iv.role_title}
                        itemKind="interview"
                        isPending={deletingId === iv.id}
                        isDisabled={deleteMutation.isPending}
                        onConfirm={() => deleteMutation.mutate(iv.id)}
                      />
                    ) : null}
                  </div>
                </li>
              ))}
            </ul>
          </div>
        )}
      </Card.Content>
    </Card>
  );
}
