"use client";

import { InlineSpinner } from "@/components/inline-spinner";
import { fetchCurrentUser, getApiErrorMessage } from "@/lib/api-client";
import { Alert, Button } from "@heroui/react";
import { useQuery } from "@tanstack/react-query";

/**
 * Verifies the authenticated backend connection in the background.
 * Stays out of the way when healthy so the workspace leads with interview plans,
 * and surfaces a retryable banner only when the API cannot be reached.
 */
export function BackendVerificationCard() {
  const { error, isError, isFetching, refetch } = useQuery({
    queryKey: ["current-user"],
    queryFn: ({ signal }) => fetchCurrentUser(signal),
  });

  if (!isError) {
    return null;
  }

  return (
    <Alert status="danger" role="alert">
      <Alert.Indicator />
      <Alert.Content>
        <Alert.Title>Workspace connection issue</Alert.Title>
        <Alert.Description>{getApiErrorMessage(error)}</Alert.Description>
        <div className="mt-2.5">
          <Button
            size="sm"
            variant="secondary"
            isPending={isFetching}
            className="rounded-lg"
            onPress={() => void refetch()}
          >
            {({ isPending }) => (
              <>
                {isPending ? <InlineSpinner /> : null}
                {isPending ? "Retrying…" : "Try again"}
              </>
            )}
          </Button>
        </div>
      </Alert.Content>
    </Alert>
  );
}
