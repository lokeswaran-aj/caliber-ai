"use client";

import { ConfirmDeleteButton } from "@/components/intake/confirm-delete-button";
import { StatusChip } from "@/components/intake/status-chip";
import { getApiErrorMessage } from "@/lib/api-client";
import { isInProgressStatus } from "@/lib/intake-api";
import { Alert, Button, Card, Separator, Skeleton } from "@heroui/react";
import type { ReactNode } from "react";

export interface IntakeListItem {
  id: string;
  status: string;
  error_message: string | null;
}

export interface IntakeDetailState<TDetail extends IntakeListItem> {
  data: TDetail | undefined;
  isPending: boolean;
  isError: boolean;
  error: unknown;
  pollingTimedOut: boolean;
  refetch: () => Promise<unknown>;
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
  isListFetching: boolean;
  isListError: boolean;
  listError: unknown;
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
 * Shared intake section shell providing saved-item selection (with focus ring and
 * `aria-pressed`), confirmed permanent deletion, live polling preview, and non-destructive
 * background refresh error handling.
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
  isListFetching,
  isListError,
  listError,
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
  const activeItem = detail.data;

  return (
    <Card>
      <Card.Header className="flex-row items-start justify-between gap-3">
        <div>
          <Card.Title>{title}</Card.Title>
          <Card.Description>{description}</Card.Description>
        </div>
        {activeItem ? <StatusChip status={activeItem.status} /> : null}
      </Card.Header>

      <Card.Content className="space-y-6">
        {inputSlot}

        <Separator />

        <div className="space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h4 className="text-xs font-medium uppercase tracking-wider text-muted">
              {listHeading} ({items.length})
            </h4>
            {isListFetching && !isListPending ? (
              <span className="text-xs text-muted">Refreshing...</span>
            ) : null}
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
            <div className="space-y-2" role="status" aria-busy="true">
              <Skeleton className="h-12 w-full rounded-lg" />
              <Skeleton className="h-12 w-full rounded-lg" />
            </div>
          ) : isListError && items.length === 0 ? (
            <Alert status="danger" role="alert">
              <Alert.Indicator />
              <Alert.Content>
                <Alert.Title>Could not load {itemKind}s</Alert.Title>
                <Alert.Description>{getApiErrorMessage(listError)}</Alert.Description>
              </Alert.Content>
            </Alert>
          ) : items.length === 0 ? (
            <p className="rounded-lg border border-dashed border-separator px-4 py-5 text-center text-sm text-muted">
              {emptyMessage}
            </p>
          ) : (
            <div className="space-y-2">
              {isListError ? (
                <Alert status="warning" role="status">
                  <Alert.Indicator />
                  <Alert.Content>
                    <Alert.Title>Could not refresh list</Alert.Title>
                    <Alert.Description>
                      Showing previously loaded {itemKind}s.{" "}
                      {getApiErrorMessage(listError)}
                    </Alert.Description>
                  </Alert.Content>
                </Alert>
              ) : null}

              <ul className="space-y-2">
                {items.map((item) => {
                  const isSelected = item.id === selectedId;
                  const label = getItemLabel(item);
                  const meta = getItemMeta(item);
                  return (
                    <li
                      key={item.id}
                      className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border p-3 transition-colors ${
                        isSelected
                          ? "border-accent bg-accent/5"
                          : "border-separator bg-surface hover:bg-surface-secondary/50"
                      }`}
                    >
                      <button
                        type="button"
                        aria-pressed={isSelected}
                        onClick={() => onSelect(item.id)}
                        className="flex min-w-0 flex-1 flex-col rounded-lg px-1 py-0.5 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                      >
                        <span className="truncate text-sm font-medium text-foreground">
                          {label}
                        </span>
                        <span className="mt-0.5 truncate text-xs text-muted">
                          {meta}
                        </span>
                      </button>

                      <div className="flex items-center gap-2">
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
          <div className="space-y-3">
            <h4 className="text-xs font-medium uppercase tracking-wider text-muted">
              {previewHeading}
            </h4>

            {detail.isPending && !activeItem ? (
              <div className="space-y-2" role="status" aria-busy="true">
                <Skeleton className="h-24 w-full rounded-xl" />
              </div>
            ) : detail.isError && !activeItem ? (
              <Alert status="danger" role="alert">
                <Alert.Indicator />
                <Alert.Content>
                  <Alert.Title>Could not load {itemKind} details</Alert.Title>
                  <Alert.Description>
                    {getApiErrorMessage(detail.error)}
                  </Alert.Description>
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
                          ? "Auto-refresh paused after 3 minutes. Click below to check status again."
                          : processingDescription}
                      </Alert.Description>
                      {detail.pollingTimedOut ? (
                        <div className="mt-2">
                          <Button
                            size="sm"
                            variant="secondary"
                            onPress={() => void detail.refetch()}
                          >
                            Check status now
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
      </Card.Content>
    </Card>
  );
}
