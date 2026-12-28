"use client";

import { ConfirmDeleteButton } from "@/components/intake/confirm-delete-button";
import { getApiErrorMessage } from "@/lib/api-client";
import {
  deleteMemory,
  intakeQueryKeys,
  listMemories,
  type MemoryStatus,
  updateMemoryStatus,
  type UserMemory,
} from "@/lib/intake-api";
import { Alert, Button } from "@heroui/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

type FilterTab = "active" | "resolved" | "all";

function getMemoryStripeClass(status: MemoryStatus): string {
  switch (status) {
    case "active":
      return "border-from-memory";
    case "resolved":
      return "border-success";
    default:
      return "border-separator";
  }
}

export function MemoryProgressSection() {
  const queryClient = useQueryClient();
  const [filter, setFilter] = useState<FilterTab>("active");
  const [actionError, setActionError] = useState<string | null>(null);

  const memoriesQuery = useQuery({
    queryKey: intakeQueryKeys.memories(),
    queryFn: ({ signal }) => listMemories(undefined, signal),
  });

  const statusMutation = useMutation({
    mutationFn: async ({
      memoryId,
      status,
    }: {
      memoryId: string;
      status: MemoryStatus;
    }) => {
      setActionError(null);
      return updateMemoryStatus(memoryId, status);
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.memories(),
      });
    },
    onError: (err) => {
      setActionError(getApiErrorMessage(err));
    },
  });

  const deleteMutation = useMutation({
    mutationFn: async (memoryId: string) => {
      setActionError(null);
      await deleteMemory(memoryId);
      return memoryId;
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.memories(),
      });
    },
    onError: (err) => {
      setActionError(getApiErrorMessage(err));
    },
  });

  const data = memoriesQuery.data;
  const counts = data?.counts ?? { active: 0, resolved: 0, dismissed: 0, total: 0 };
  const allItems: UserMemory[] = data?.items ?? [];

  if (memoriesQuery.isPending || counts.total === 0) {
    return null;
  }

  const visibleItems = allItems.filter((item) => {
    if (filter === "active") {
      return item.status === "active";
    }
    if (filter === "resolved") {
      return item.status === "resolved";
    }
    return true;
  });

  const busyId = statusMutation.isPending
    ? (statusMutation.variables?.memoryId ?? null)
    : deleteMutation.isPending
      ? (deleteMutation.variables ?? null)
      : null;

  const tabs: Array<{ id: FilterTab; label: string; count: number }> = [
    { id: "active", label: "Active", count: counts.active },
    { id: "resolved", label: "Mastered", count: counts.resolved },
    { id: "all", label: "All", count: counts.total },
  ];

  return (
    <section aria-labelledby="interview-memory-heading" className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            <h2
              id="interview-memory-heading"
              className="text-base font-semibold tracking-tight text-foreground"
            >
              Interview memory
            </h2>
            <span className="font-mono text-xs tabular-nums text-muted">
              {counts.active} active · {counts.resolved} mastered
            </span>
          </div>
          <p className="mt-0.5 text-sm text-muted">
            Technical gaps from past rounds are woven into your next interview
            automatically until you master them.
          </p>
        </div>

        <div
          role="tablist"
          aria-label="Filter interview memories"
          className="inline-flex shrink-0 items-center gap-1 border-b border-separator sm:border-b-0"
        >
          {tabs.map((tab) => {
            const isSelected = filter === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={isSelected}
                onClick={() => setFilter(tab.id)}
                className={`keyboard-focus rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors ${
                  isSelected
                    ? "bg-surface-secondary text-foreground"
                    : "text-muted hover:text-foreground"
                }`}
              >
                {tab.label}{" "}
                <span className="font-mono tabular-nums text-muted">
                  {tab.count}
                </span>
              </button>
            );
          })}
        </div>
      </div>

      {actionError ? (
        <Alert status="danger" role="alert">
          <Alert.Indicator />
          <Alert.Content>
            <Alert.Title>Could not update memory</Alert.Title>
            <Alert.Description>{actionError}</Alert.Description>
          </Alert.Content>
        </Alert>
      ) : null}

      {memoriesQuery.isError ? (
        <Alert status="warning" role="status">
          <Alert.Indicator />
          <Alert.Content>
            <Alert.Title>Could not refresh interview memory</Alert.Title>
            <Alert.Description>
              {getApiErrorMessage(memoriesQuery.error)}
            </Alert.Description>
            <Button
              size="sm"
              variant="secondary"
              className="mt-2.5"
              onPress={() => void memoriesQuery.refetch()}
            >
              Try again
            </Button>
          </Alert.Content>
        </Alert>
      ) : null}

      {visibleItems.length === 0 ? (
        <p className="border-y border-separator py-5 text-sm text-muted">
          {filter === "active"
            ? "All tracked gaps are mastered or dismissed. Complete another round to capture new focus areas."
            : "No mastered gaps yet. Retake an interview to test and clear your active gaps."}
        </p>
      ) : (
        <ul className="divide-y divide-separator border-y border-separator">
          {visibleItems.map((memory) => {
            const isRowBusy = busyId === memory.id;
            return (
              <li key={memory.id} className="py-4">
                <div
                  className={`border-l-[3px] pl-3.5 ${getMemoryStripeClass(memory.status)}`}
                >
                  <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                    <div className="min-w-0 space-y-1.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-medium text-foreground">
                          {memory.topic}
                        </span>
                        {memory.status === "resolved" ? (
                          <span className="inline-flex items-center rounded bg-success-soft px-1.5 py-0.5 text-[11px] font-medium text-success-soft-foreground">
                            Mastered
                          </span>
                        ) : memory.status === "dismissed" ? (
                          <span className="inline-flex items-center rounded bg-surface-secondary px-1.5 py-0.5 text-[11px] font-medium text-muted">
                            Dismissed
                          </span>
                        ) : (
                          <span className="inline-flex items-center rounded bg-from-memory px-1.5 py-0.5 text-[11px] font-medium text-from-memory-ink">
                            Next round
                          </span>
                        )}
                        {memory.occurrence_count > 1 ? (
                          <span className="font-mono text-[11px] tabular-nums text-muted">
                            Seen {memory.occurrence_count}×
                          </span>
                        ) : null}
                      </div>

                      <p className="max-w-[68ch] text-sm leading-relaxed text-foreground/90">
                        {memory.past_mistake}
                      </p>
                      <p className="max-w-[68ch] text-xs leading-relaxed text-muted">
                        <span className="font-medium text-foreground/80">
                          Mastery bar:
                        </span>{" "}
                        {memory.expected_mastery}
                      </p>

                      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 pt-0.5 text-xs text-muted">
                        {memory.source_interview_id ? (
                          <Link
                            href={`/interviews/${memory.source_interview_id}/report`}
                            className="keyboard-focus text-link rounded-sm hover:text-foreground"
                          >
                            From {memory.source_role_title ?? "earlier round"}
                          </Link>
                        ) : null}
                        {memory.status === "resolved" &&
                        memory.resolved_interview_id ? (
                          <Link
                            href={`/interviews/${memory.resolved_interview_id}/report`}
                            className="keyboard-focus text-link rounded-sm text-success hover:opacity-80"
                          >
                            Mastered in{" "}
                            {memory.resolved_role_title ?? "follow-up round"}
                          </Link>
                        ) : null}
                      </div>
                    </div>

                    <div className="flex shrink-0 flex-wrap items-center gap-3 text-xs sm:justify-end">
                      {memory.status === "active" ? (
                        <>
                          <button
                            type="button"
                            disabled={isRowBusy}
                            onClick={() =>
                              statusMutation.mutate({
                                memoryId: memory.id,
                                status: "resolved",
                              })
                            }
                            className="keyboard-focus text-link rounded-sm font-medium text-foreground disabled:opacity-50"
                          >
                            Mark mastered
                          </button>
                          <button
                            type="button"
                            disabled={isRowBusy}
                            onClick={() =>
                              statusMutation.mutate({
                                memoryId: memory.id,
                                status: "dismissed",
                              })
                            }
                            className="keyboard-focus text-link rounded-sm text-muted hover:text-foreground disabled:opacity-50"
                          >
                            Dismiss
                          </button>
                        </>
                      ) : (
                        <button
                          type="button"
                          disabled={isRowBusy}
                          onClick={() =>
                            statusMutation.mutate({
                              memoryId: memory.id,
                              status: "active",
                            })
                          }
                          className="keyboard-focus text-link rounded-sm font-medium text-foreground disabled:opacity-50"
                        >
                          {memory.status === "resolved"
                            ? "Practice again"
                            : "Restore"}
                        </button>
                      )}

                      <ConfirmDeleteButton
                        itemName={memory.topic}
                        itemKind="memory"
                        isPending={
                          deleteMutation.isPending &&
                          deleteMutation.variables === memory.id
                        }
                        isDisabled={busyId !== null}
                        onConfirm={() => deleteMutation.mutate(memory.id)}
                      />
                    </div>
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
