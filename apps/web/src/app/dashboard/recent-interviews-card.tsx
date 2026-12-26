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
import { Alert, Button, Skeleton } from "@heroui/react";
import { buttonVariants } from "@heroui/styles";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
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

export function RecentInterviewsCard() {
  const queryClient = useQueryClient();
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const interviewsQuery = useQuery({
    queryKey: intakeQueryKeys.interviews(),
    queryFn: ({ signal }) => listInterviews(signal),
    refetchInterval: getListPollInterval,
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

  const interviews = interviewsQuery.data ?? [];
  const deletingId = deleteMutation.isPending
    ? (deleteMutation.variables ?? null)
    : null;

  return (
    <section
      aria-labelledby="recent-interviews-heading"
      className="space-y-4"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h2
            id="recent-interviews-heading"
            className="text-base font-semibold tracking-tight text-foreground"
          >
            Interview Plans
          </h2>
          <p className="mt-0.5 text-sm text-muted">
            Tailored rounds built from your resume and target job descriptions.
          </p>
        </div>
        {interviews.length > 0 ? (
          <span className="font-mono text-xs tabular-nums text-muted">
            {interviews.length} {interviews.length === 1 ? "plan" : "plans"}
          </span>
        ) : null}
      </div>

      <div>
        {deleteError ? (
          <div className="mb-4">
            <Alert status="danger" role="alert">
              <Alert.Indicator />
              <Alert.Content>
                <Alert.Title>Could not delete interview</Alert.Title>
                <Alert.Description>{deleteError}</Alert.Description>
              </Alert.Content>
            </Alert>
          </div>
        ) : null}

        {interviewsQuery.isPending && interviews.length === 0 ? (
          <div
            className="divide-y divide-separator border-y border-separator"
            role="status"
            aria-busy="true"
            aria-label="Loading interview plans"
          >
            <div className="py-4">
              <Skeleton className="h-10 w-full rounded-md" />
            </div>
            <div className="py-4">
              <Skeleton className="h-10 w-full rounded-md" />
            </div>
            <div className="py-4">
              <Skeleton className="h-10 w-full rounded-md" />
            </div>
          </div>
        ) : interviewsQuery.isError && interviews.length === 0 ? (
          <Alert status="danger" role="alert">
            <Alert.Indicator />
            <Alert.Content>
              <Alert.Title>Could not load interview plans</Alert.Title>
              <Alert.Description>
                {getApiErrorMessage(interviewsQuery.error)}
              </Alert.Description>
              <div className="mt-2.5">
                <Button
                  size="sm"
                  variant="secondary"
                  className="rounded-lg"
                  onPress={() => void interviewsQuery.refetch()}
                >
                  Try again
                </Button>
              </div>
            </Alert.Content>
          </Alert>
        ) : interviews.length === 0 ? (
          <div className="border-t border-separator py-14 text-center">
            <p className="text-sm font-semibold text-foreground">
              No interview plans yet
            </p>
            <p className="mx-auto mt-1.5 max-w-md text-sm text-muted">
              Upload your resume and a target role—or load a sample role pair in
              one click—to generate your first tailored interview brief.
            </p>
            <div className="mt-5">
              <Link
                href="/interviews/new"
                className={`${buttonVariants({ variant: "primary", size: "sm" })} rounded-lg`}
              >
                Create your first plan
              </Link>
            </div>
          </div>
        ) : (
          <div className="space-y-4">
            {interviewsQuery.isError ? (
              <Alert status="warning" role="status">
                <Alert.Indicator />
                <Alert.Content>
                  <Alert.Title>Could not refresh interviews</Alert.Title>
                  <Alert.Description>
                    Showing previously loaded plans.{" "}
                    {getApiErrorMessage(interviewsQuery.error)}
                  </Alert.Description>
                  <div className="mt-2">
                    <Button
                      size="sm"
                      variant="secondary"
                      className="rounded-lg"
                      onPress={() => void interviewsQuery.refetch()}
                    >
                      Try again
                    </Button>
                  </div>
                </Alert.Content>
              </Alert>
            ) : null}

            <ul className="divide-y divide-separator border-y border-separator">
              {interviews.map((iv) => {
                const createdLabel = formatShortDate(iv.created_at);
                return (
                  <li
                    key={iv.id}
                    className="flex flex-col gap-3 px-2 py-4 transition-colors hover:bg-surface/75 sm:flex-row sm:items-center sm:justify-between sm:px-3"
                  >
                    <Link
                      href={`/interviews/${iv.id}`}
                      className="group flex min-w-0 flex-1 items-center justify-between gap-4 rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
                    >
                      <div className="min-w-0">
                        <span className="block truncate text-sm font-semibold text-foreground transition-colors group-hover:text-accent">
                          {iv.role_title}
                        </span>
                        <span className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-muted">
                          {iv.company_name ? (
                            <span className="truncate">{iv.company_name}</span>
                          ) : null}
                          {iv.company_name ? (
                            <span aria-hidden="true">&middot;</span>
                          ) : null}
                          <span className="font-mono tabular-nums">
                            {iv.target_duration_min} min
                          </span>
                          {createdLabel ? (
                            <>
                              <span aria-hidden="true">&middot;</span>
                              <span className="tabular-nums">
                                {createdLabel}
                              </span>
                            </>
                          ) : null}
                        </span>
                      </div>

                      <div className="flex shrink-0 items-center gap-2.5">
                        <StatusChip status={iv.status} size="sm" />
                        <svg
                          aria-hidden="true"
                          viewBox="0 0 16 16"
                          fill="none"
                          stroke="currentColor"
                          strokeWidth="1.75"
                          className="hidden size-3.5 text-muted transition-transform duration-150 group-hover:translate-x-0.5 group-hover:text-foreground sm:block"
                        >
                          <path
                            d="M6 3.5L10.5 8L6 12.5"
                            strokeLinecap="round"
                            strokeLinejoin="round"
                          />
                        </svg>
                      </div>
                    </Link>

                    <div className="flex shrink-0 items-center justify-end gap-2 border-t border-separator pt-2.5 sm:border-t-0 sm:pt-0">
                      <ConfirmDeleteButton
                        itemName={iv.role_title}
                        itemKind="interview plan"
                        isPending={deletingId === iv.id}
                        isDisabled={deleteMutation.isPending}
                        onConfirm={() => deleteMutation.mutate(iv.id)}
                      />
                    </div>
                  </li>
                );
              })}
            </ul>
          </div>
        )}
      </div>
    </section>
  );
}
