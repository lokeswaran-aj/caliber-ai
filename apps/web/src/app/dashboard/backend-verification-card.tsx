"use client";

import {
  ApiClientError,
  fetchCurrentUser,
  type MeResponse,
} from "@/lib/api-client";
import { Alert, Button, Card, Chip, Skeleton } from "@heroui/react";
import { useEffect, useState } from "react";

type ApiStatus =
  | { state: "loading" }
  | { state: "verified"; data: MeResponse }
  | { state: "error"; message: string; code: string };

export function BackendVerificationCard() {
  const [apiStatus, setApiStatus] = useState<ApiStatus>({ state: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();

    async function runVerification() {
      try {
        const data = await fetchCurrentUser(controller.signal);
        if (controller.signal.aborted) {
          return;
        }
        setApiStatus({ state: "verified", data });
      } catch (err) {
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        if (err instanceof ApiClientError) {
          setApiStatus({
            state: "error",
            message: err.message,
            code: err.code,
          });
          return;
        }
        setApiStatus({
          state: "error",
          message: "Unexpected error verifying backend identity.",
          code: "UNKNOWN_ERROR",
        });
      }
    }

    void runVerification();
    return () => controller.abort();
  }, [attempt]);

  function handleRetry() {
    setApiStatus({ state: "loading" });
    setAttempt((current) => current + 1);
  }

  return (
    <Card className="lg:col-span-7">
      <Card.Header className="flex-row items-start justify-between gap-3">
        <div>
          <Card.Title>FastAPI Identity Verification</Card.Title>
          <Card.Description>
            Live EdDSA JWT verification against{" "}
            <code className="font-mono text-xs">GET /api/me</code>
          </Card.Description>
        </div>
        {apiStatus.state === "verified" ? (
          <Chip color="success" variant="soft" size="sm">
            200 OK
          </Chip>
        ) : apiStatus.state === "error" ? (
          <Chip color="danger" variant="soft" size="sm">
            {apiStatus.code}
          </Chip>
        ) : (
          <Chip color="default" variant="soft" size="sm">
            Verifying
          </Chip>
        )}
      </Card.Header>

      <Card.Content>
        {apiStatus.state === "loading" ? (
          <div
            className="space-y-3 py-1"
            role="status"
            aria-busy="true"
            aria-label="Verifying backend token"
          >
            <Skeleton className="h-4 w-3/4 rounded" />
            <Skeleton className="h-4 w-2/3 rounded" />
            <Skeleton className="h-4 w-1/2 rounded" />
          </div>
        ) : apiStatus.state === "error" ? (
          <Alert status="danger" role="alert">
            <Alert.Indicator />
            <Alert.Content>
              <Alert.Title>Backend verification failed</Alert.Title>
              <Alert.Description>{apiStatus.message}</Alert.Description>
            </Alert.Content>
          </Alert>
        ) : (
          <dl className="grid grid-cols-1 gap-3 text-sm sm:grid-cols-2">
            <div className="rounded-lg bg-surface-secondary p-3 sm:col-span-2">
              <dt className="text-xs font-medium text-muted">
                Verified User ID
              </dt>
              <dd className="mt-1 break-all font-mono text-xs text-foreground">
                {apiStatus.data.user_id}
              </dd>
            </div>
            <div className="rounded-lg bg-surface-secondary p-3">
              <dt className="text-xs font-medium text-muted">Verified Email</dt>
              <dd className="mt-1 truncate text-foreground">
                {apiStatus.data.email ?? "—"}
              </dd>
            </div>
            <div className="rounded-lg bg-surface-secondary p-3">
              <dt className="text-xs font-medium text-muted">Verified Name</dt>
              <dd className="mt-1 truncate text-foreground">
                {apiStatus.data.name ?? "—"}
              </dd>
            </div>
          </dl>
        )}
      </Card.Content>

      <Card.Footer className="justify-end border-t border-separator pt-3">
        <Button
          size="sm"
          variant="secondary"
          isDisabled={apiStatus.state === "loading"}
          onPress={handleRetry}
        >
          {apiStatus.state === "error"
            ? "Retry verification"
            : "Re-verify token"}
        </Button>
      </Card.Footer>
    </Card>
  );
}
