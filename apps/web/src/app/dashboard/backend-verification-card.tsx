"use client";

import { fetchCurrentUser, getApiErrorMessage } from "@/lib/api-client";
import { Alert, Button, Card, Chip, Skeleton, Spinner } from "@heroui/react";
import { useQuery } from "@tanstack/react-query";

export function BackendVerificationCard() {
  const { data, error, isPending, isFetching, isError, refetch } = useQuery({
    queryKey: ["current-user"],
    queryFn: ({ signal }) => fetchCurrentUser(signal),
  });

  return (
    <Card className="lg:col-span-7">
      <Card.Header className="flex-row items-start justify-between gap-3">
        <div>
          <Card.Title>Workspace Connection</Card.Title>
          <Card.Description>
            Live account verification with the Caliber AI service
          </Card.Description>
        </div>
        {isPending ? (
          <Chip color="default" variant="soft" size="sm">
            Checking
          </Chip>
        ) : isError ? (
          <Chip color="danger" variant="soft" size="sm">
            Unavailable
          </Chip>
        ) : (
          <Chip color="success" variant="soft" size="sm">
            Connected
          </Chip>
        )}
      </Card.Header>

      <Card.Content>
        {isPending ? (
          <div
            className="space-y-3 py-1"
            role="status"
            aria-busy="true"
            aria-label="Checking workspace connection"
          >
            <Skeleton className="h-4 w-3/4 rounded" />
            <Skeleton className="h-4 w-2/3 rounded" />
            <Skeleton className="h-4 w-1/2 rounded" />
          </div>
        ) : isError || !data ? (
          <Alert status="danger" role="alert">
            <Alert.Indicator />
            <Alert.Content>
              <Alert.Title>Unable to verify account</Alert.Title>
              <Alert.Description>{getApiErrorMessage(error)}</Alert.Description>
            </Alert.Content>
          </Alert>
        ) : (
          <dl className="grid grid-cols-1 gap-3 text-sm sm:grid-cols-2">
            <div className="rounded-lg bg-surface-secondary p-3 sm:col-span-2">
              <dt className="text-xs font-medium text-muted">Account ID</dt>
              <dd className="mt-1 break-all font-mono text-xs text-foreground">
                {data.user_id}
              </dd>
            </div>
            <div className="rounded-lg bg-surface-secondary p-3">
              <dt className="text-xs font-medium text-muted">Email</dt>
              <dd className="mt-1 truncate text-foreground">
                {data.email ?? "—"}
              </dd>
            </div>
            <div className="rounded-lg bg-surface-secondary p-3">
              <dt className="text-xs font-medium text-muted">Name</dt>
              <dd className="mt-1 truncate text-foreground">
                {data.name ?? "—"}
              </dd>
            </div>
          </dl>
        )}
      </Card.Content>

      <Card.Footer className="justify-end border-t border-separator pt-3">
        <Button
          size="sm"
          variant="secondary"
          isPending={isFetching}
          onPress={() => void refetch()}
        >
          {({ isPending: pending }) => (
            <>
              {pending ? <Spinner color="current" size="sm" /> : null}
              {pending
                ? isError
                  ? "Retrying..."
                  : "Refreshing..."
                : isError
                  ? "Try again"
                  : "Refresh status"}
            </>
          )}
        </Button>
      </Card.Footer>
    </Card>
  );
}
