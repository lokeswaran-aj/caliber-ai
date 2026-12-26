"use client";

import { DisclosureIcon } from "@/components/disclosure-icon";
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
  title?: string;
  description?: string;
  inputSlot: ReactNode;
  savedLabel: string;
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
 * Shared intake panel. Keeps the upload/paste input always visible so users
 * immediately see how to add a resume or job posting, with saved items below.
 */
export function IntakeSectionShell<
  TItem extends IntakeListItem,
  TDetail extends IntakeListItem,
>({
  title,
  description,
  inputSlot,
  savedLabel,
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
  const hasItems = items.length > 0;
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
          : `Your ${itemKind} could not be read.`,
      );
    }
    prevStateRef.current = { id: activeId, status: activeStatus };
  }, [activeId, activeStatus, itemKind]);

  return (
    <section
      aria-labelledby={title ? headingId : undefined}
      className="flex min-w-0 flex-col"
    >
      {title ? (
        <div>
          <h2 id={headingId} className="text-base font-semibold tracking-tight">
            {title}
          </h2>
          {description ? (
            <p className="mt-1 text-sm text-muted">{description}</p>
          ) : null}
        </div>
      ) : null}

      <span className="sr-only" aria-live="polite">
        {liveStatusMessage}
      </span>

      <div className={title ? "mt-4" : ""}>{inputSlot}</div>

      <div className="mt-5 space-y-2.5">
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
            role="status"
            aria-busy="true"
            aria-label={`Loading saved ${itemKind}s`}
          >
            <Skeleton className="h-12 w-full rounded-md" />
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
                <Button size="sm" variant="secondary" onPress={onRetryList}>
                  Try again
                </Button>
              </div>
            </Alert.Content>
          </Alert>
        ) : !hasItems ? (
          <p className="border-t border-separator pt-3 text-xs text-muted">
            No saved {itemKind}s yet. Add one above to use it in your interview.
          </p>
        ) : (
          <div className="space-y-1.5">
            <p className="text-xs font-medium text-muted">{savedLabel}</p>

            {isListError ? (
              <Alert status="warning" role="status">
                <Alert.Indicator />
                <Alert.Content>
                  <Alert.Title>Could not refresh list</Alert.Title>
                  <Alert.Description>
                    These are the {itemKind}s we loaded earlier.{" "}
                    {getApiErrorMessage(listError)}
                  </Alert.Description>
                  <div className="mt-2">
                    <Button size="sm" variant="secondary" onPress={onRetryList}>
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
                return (
                  <li
                    key={item.id}
                    className={`flex items-center gap-2 pr-1 transition-colors ${
                      isSelected
                        ? "bg-surface-secondary/60"
                        : "hover:bg-surface-secondary/40"
                    }`}
                  >
                    <button
                      type="button"
                      aria-pressed={isSelected}
                      onClick={() => onSelect(item.id)}
                      className="keyboard-focus flex min-h-12 min-w-0 flex-1 items-center gap-2.5 py-2.5 pl-2 text-left"
                    >
                      <span
                        aria-hidden="true"
                        className={`flex size-4 shrink-0 items-center justify-center rounded-full border bg-background ${
                          isSelected
                            ? "border-foreground"
                            : "border-field-border"
                        }`}
                      >
                        {isSelected ? (
                          <span className="size-2 rounded-full bg-foreground" />
                        ) : null}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm font-medium">
                          {label}
                        </span>
                        <span className="block truncate text-xs text-muted">
                          {getItemMeta(item)}
                        </span>
                      </span>
                      {item.status !== "ready" ? (
                        <StatusChip status={item.status} />
                      ) : null}
                    </button>
                    <ConfirmDeleteButton
                      itemName={label}
                      itemKind={itemKind}
                      isPending={deletingId === item.id}
                      isDisabled={isDeletePending}
                      onConfirm={() => onDelete(item.id)}
                    />
                  </li>
                );
              })}
            </ul>
          </div>
        )}
      </div>

      {selectedId ? (
        <div className="mt-1.5">
          {detail.isPending && !activeItem ? (
            <div
              role="status"
              aria-busy="true"
              aria-label={`Loading ${itemKind} details`}
            >
              <Skeleton className="h-7 w-44 rounded-md" />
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
                    <Alert.Title>Could not refresh this</Alert.Title>
                    <Alert.Description>
                      These are the details we loaded earlier.{" "}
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
                        ? "This is taking longer than usual"
                        : activeItem.status === "queued"
                          ? queuedTitle
                          : processingTitle}
                    </Alert.Title>
                    <Alert.Description>
                      {detail.pollingTimedOut
                        ? "We stopped checking after 3 minutes. Check again to pick it back up."
                        : processingDescription}
                    </Alert.Description>
                    {detail.pollingTimedOut ? (
                      <div className="mt-2">
                        <Button
                          size="sm"
                          variant="secondary"
                          isPending={detail.isFetching}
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
                <details key={activeItem.id} className="group">
                  <summary className="keyboard-focus inline-flex min-h-9 cursor-pointer list-none items-center gap-1.5 rounded-md text-xs font-medium text-muted hover:text-foreground [&::-webkit-details-marker]:hidden">
                    <DisclosureIcon />
                    {previewHeading}
                  </summary>
                  <div className="mt-2 border-l-2 border-separator py-1 pl-4 text-sm">
                    {renderReadyPreview(activeItem)}
                  </div>
                </details>
              )}
            </div>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
