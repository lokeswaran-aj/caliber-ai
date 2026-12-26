"use client";

import { InlineSpinner } from "@/components/inline-spinner";
import { ConfirmDeleteButton } from "@/components/intake/confirm-delete-button";
import { StatusChip } from "@/components/intake/status-chip";
import { getApiErrorMessage } from "@/lib/api-client";
import { isInProgressStatus, isTerminalStatus } from "@/lib/intake-api";
import { Alert, Button, Skeleton } from "@heroui/react";
import { type ReactNode, useEffect, useId, useRef, useState } from "react";

export interface IntakeListItem {
  id: string;
  status: string;
  error_message: string | null;
}

export interface IntakeDetailState<TDetail extends IntakeListItem> {
  data: TDetail | undefined;
  isPending: boolean;
  isFetching: boolean;
  isError: boolean;
  error: unknown;
  pollingTimedOut: boolean;
  refetch: () => Promise<unknown>;
  resetAndRefetch: () => Promise<unknown>;
}

export interface IntakeSectionShellProps<
  TItem extends IntakeListItem,
  TDetail extends IntakeListItem,
> {
  title: ReactNode;
  description: string;
  inputSlot: ReactNode;
  listHeading: string;
  emptyMessage: string;
  itemKind: string;
  items: TItem[];
  isListPending: boolean;
  isListError: boolean;
  listError: unknown;
  onRetryList: () => void;
  selectedId: string | null;
  onSelect: (id: string) => void;
  getItemLabel: (item: TItem) => string;
  getItemMeta: (item: TItem) => string;
  deletingId: string | null;
  isDeletePending: boolean;
  deleteError: string | null;
  onDelete: (id: string) => void;
  previewHeading: string;
  detail: IntakeDetailState<TDetail>;
  queuedTitle: string;
  processingTitle: string;
  processingDescription: string;
  failedTitle: string;
  failedFallback: string;
  renderReadyPreview: (detail: TDetail) => ReactNode;
}

/**
 * Shared intake panel with hairline-divided input, saved-document selection,
 * confirmed deletion, and live extraction preview.
 */
export function IntakeSectionShell<
  TItem extends IntakeListItem,
  TDetail extends IntakeListItem,
>({
  title,
  description,
  inputSlot,
  listHeading,
  emptyMessage,
  itemKind,
  items,
  isListPending,
  isListError,
  listError,
  onRetryList,
  selectedId,
  onSelect,
  getItemLabel,
  getItemMeta,
  deletingId,
  isDeletePending,
  deleteError,
  onDelete,
  previewHeading,
  detail,
  queuedTitle,
  processingTitle,
  processingDescription,
  failedTitle,
  failedFallback,
  renderReadyPreview,
}: IntakeSectionShellProps<TItem, TDetail>) {
  const headingId = useId();
  const activeItem = detail.data;
  const activeId = activeItem?.id ?? null;
  const activeStatus = activeItem?.status;
  const prevStateRef = useRef<{
    id: string | null;
    status: string | undefined;
  }>({ id: null, status: undefined });
  const [liveStatusMessage, setLiveStatusMessage] = useState("");

  useEffect(() => {
    if (
      activeId !== null &&
      prevStateRef.current.id === activeId &&
      isInProgressStatus(prevStateRef.current.status) &&
      isTerminalStatus(activeStatus)
    ) {
      setLiveStatusMessage(
        activeStatus === "ready"
          ? `Your ${itemKind} is ready.`
          : `Your ${itemKind} extraction failed.`,
      );
    }
    prevStateRef.current = { id: activeId, status: activeStatus };
  }, [activeId, activeStatus, itemKind]);

  return (
    <section aria-labelledby={headingId} className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2
            id={headingId}
            className="text-lg font-semibold tracking-tight text-foreground"
          >
            {title}
          </h2>
          <p className="mt-0.5 text-sm text-muted">{description}</p>
        </div>
        {activeItem && activeItem.status !== "ready" ? (
          <StatusChip status={activeItem.status} />
        ) : null}
      </div>

      <span className="sr-only" aria-live="polite">
        {liveStatusMessage}
      </span>

      <div>{inputSlot}</div>

      <div className="space-y-3 pt-1">
        <div className="flex items-baseline justify-between gap-2">
          <h3 className="text-sm font-semibold text-foreground">
            {listHeading}
          </h3>
          <span className="font-mono text-xs tabular-nums text-muted">
            {items.length} saved
          </span>
        </div>

        {deleteError ? (
          <Alert status="danger" role="alert">
            <Alert.Indicator />
            <Alert.Content>
              <Alert.Title>Could not delete {itemKind}</Alert.Title>
              <Alert.Description>{deleteError}</Alert.Description>
            </Alert.Content>
          </Alert>
        ) : null}

        {isListPending ? (
          <div
            className="divide-y divide-separator border-y border-separator"
            role="status"
            aria-busy="true"
            aria-label={`Loading saved ${itemKind}s`}
          >
            <div className="py-3">
              <Skeleton className="h-9 w-full rounded-md" />
            </div>
            <div className="py-3">
              <Skeleton className="h-9 w-full rounded-md" />
            </div>
          </div>
        ) : isListError && items.length === 0 ? (
          <Alert status="danger" role="alert">
            <Alert.Indicator />
            <Alert.Content>
              <Alert.Title>Could not load {itemKind}s</Alert.Title>
              <Alert.Description>
                {getApiErrorMessage(listError)}
              </Alert.Description>
              <div className="mt-2">
                <Button
                  size="sm"
                  variant="secondary"
                  className="rounded-lg"
                  onPress={onRetryList}
                >
                  Try again
                </Button>
              </div>
            </Alert.Content>
          </Alert>
        ) : items.length === 0 ? (
          <p className="border-y border-separator py-5 text-sm text-muted">
            {emptyMessage}
          </p>
        ) : (
          <div className="space-y-2.5">
            {isListError ? (
              <Alert status="warning" role="status">
                <Alert.Indicator />
                <Alert.Content>
                  <Alert.Title>Could not refresh list</Alert.Title>
                  <Alert.Description>
                    Showing previously loaded {itemKind}s.{" "}
                    {getApiErrorMessage(listError)}
                  </Alert.Description>
                  <div className="mt-2">
                    <Button
                      size="sm"
                      variant="secondary"
                      className="rounded-lg"
                      onPress={onRetryList}
                    >
                      Try again
                    </Button>
                  </div>
                </Alert.Content>
              </Alert>
            ) : null}

            <ul className="divide-y divide-separator border-y border-separator">
              {items.map((item) => {
                const isSelected = item.id === selectedId;
                const label = getItemLabel(item);
                const meta = getItemMeta(item);
                return (
                  <li
                    key={item.id}
                    className={`flex flex-col gap-2.5 px-2.5 py-3 transition-colors sm:flex-row sm:items-center sm:justify-between ${
                      isSelected
                        ? "bg-accent-soft/45"
                        : "hover:bg-surface/75"
                    }`}
                  >
                    <button
                      type="button"
                      aria-pressed={isSelected}
                      onClick={() => onSelect(item.id)}
                      className="flex min-w-0 flex-1 items-center gap-3 rounded-md px-0.5 py-0.5 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
                    >
                      <span
                        aria-hidden="true"
                        className={`flex size-4 shrink-0 items-center justify-center rounded-full border transition-colors ${
                          isSelected
                            ? "border-accent bg-surface"
                            : "border-field-border bg-surface"
                        }`}
                      >
                        {isSelected ? (
                          <span className="size-2 rounded-full bg-accent" />
                        ) : null}
                      </span>
                      <span className="flex min-w-0 flex-1 flex-col">
                        <span className="truncate text-sm font-medium text-foreground">
                          {label}
                        </span>
                        <span className="mt-0.5 truncate text-xs text-muted">
                          {meta}
                        </span>
                      </span>
                    </button>

                    <div className="flex shrink-0 items-center justify-between gap-2 pl-7 sm:justify-end sm:pl-0">
                      <StatusChip status={item.status} size="sm" />
                      <ConfirmDeleteButton
                        itemName={label}
                        itemKind={itemKind}
                        isPending={deletingId === item.id}
                        isDisabled={isDeletePending}
                        onConfirm={() => onDelete(item.id)}
                      />
                    </div>
                  </li>
                );
              })}
            </ul>
          </div>
        )}
      </div>

      {selectedId ? (
        <div className="space-y-3 pt-1">
          <h3 className="text-sm font-semibold text-foreground">
            {previewHeading}
          </h3>

          {detail.isPending && !activeItem ? (
            <div
              className="space-y-2"
              role="status"
              aria-busy="true"
              aria-label={`Loading ${itemKind} details`}
            >
              <Skeleton className="h-20 w-full rounded-lg" />
            </div>
          ) : detail.isError && !activeItem ? (
            <Alert status="danger" role="alert">
              <Alert.Indicator />
              <Alert.Content>
                <Alert.Title>Could not load {itemKind} details</Alert.Title>
                <Alert.Description>
                  {getApiErrorMessage(detail.error)}
                </Alert.Description>
                <div className="mt-2">
                  <Button
                    size="sm"
                    variant="secondary"
                    className="rounded-lg"
                    onPress={() => void detail.refetch()}
                  >
                    Try again
                  </Button>
                </div>
              </Alert.Content>
            </Alert>
          ) : activeItem ? (
            <div className="space-y-3">
              {detail.isError ? (
                <Alert status="warning" role="status">
                  <Alert.Indicator />
                  <Alert.Content>
                    <Alert.Title>Background refresh failed</Alert.Title>
                    <Alert.Description>
                      Showing last loaded details.{" "}
                      {getApiErrorMessage(detail.error)}
                    </Alert.Description>
                  </Alert.Content>
                </Alert>
              ) : null}

              {isInProgressStatus(activeItem.status) ? (
                <Alert status="accent" role="status">
                  <Alert.Indicator />
                  <Alert.Content>
                    <Alert.Title>
                      {detail.pollingTimedOut
                        ? "Extraction is taking longer than expected"
                        : activeItem.status === "queued"
                          ? queuedTitle
                          : processingTitle}
                    </Alert.Title>
                    <Alert.Description>
                      {detail.pollingTimedOut
                        ? "Auto-refresh paused after 3 minutes. Check status again to resume."
                        : processingDescription}
                    </Alert.Description>
                    {detail.pollingTimedOut ? (
                      <div className="mt-2">
                        <Button
                          size="sm"
                          variant="secondary"
                          isPending={detail.isFetching}
                          className="rounded-lg"
                          onPress={() => void detail.resetAndRefetch()}
                        >
                          {({ isPending }) => (
                            <>
                              {isPending ? <InlineSpinner /> : null}
                              {isPending ? "Checking…" : "Check status now"}
                            </>
                          )}
                        </Button>
                      </div>
                    ) : null}
                  </Alert.Content>
                </Alert>
              ) : activeItem.status === "failed" ? (
                <Alert status="danger" role="alert">
                  <Alert.Indicator />
                  <Alert.Content>
                    <Alert.Title>{failedTitle}</Alert.Title>
                    <Alert.Description>
                      {activeItem.error_message ?? failedFallback}
                    </Alert.Description>
                  </Alert.Content>
                </Alert>
              ) : (
                renderReadyPreview(activeItem)
              )}
            </div>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
