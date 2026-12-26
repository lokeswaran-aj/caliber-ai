"use client";

import { isInProgressStatus, isTerminalStatus } from "@/lib/intake-api";
import { type QueryKey, useQuery } from "@tanstack/react-query";
import axios from "axios";
import { useCallback, useEffect, useRef, useState } from "react";

const DEFAULT_POLL_INTERVAL_MS = 2_000;
const DEFAULT_MAX_POLL_DURATION_MS = 3 * 60 * 1000;

interface HasStatus {
  status: string;
}

export interface UsePollingResourceOptions<TData extends HasStatus> {
  queryKey: QueryKey;
  queryFn: (signal?: AbortSignal) => Promise<TData>;
  enabled: boolean;
  pollIntervalMs?: number;
  maxPollDurationMs?: number;
  onTerminal?: (data: TData) => void;
}

function isNonRetryableHttpError(error: unknown): boolean {
  if (!axios.isAxiosError(error)) {
    return false;
  }
  const status = error.response?.status;
  return status === 401 || status === 403 || status === 404;
}

/**
 * Reusable TanStack Query hook for polling async backend jobs (`queued` -> `ready`/`failed`).
 *
 * Automatically stops polling on terminal states, 401/403/404 errors, unmount, or after
 * `maxPollDurationMs` (default 3 minutes). Exposes `resetAndRefetch()` so manual retry
 * restarts the polling window cleanly, and invokes `onTerminal` once when transitioning
 * from in-progress to a terminal state.
 */
export function usePollingResource<TData extends HasStatus>({
  queryKey,
  queryFn,
  enabled,
  pollIntervalMs = DEFAULT_POLL_INTERVAL_MS,
  maxPollDurationMs = DEFAULT_MAX_POLL_DURATION_MS,
  onTerminal,
}: UsePollingResourceOptions<TData>) {
  const [timedOutKey, setTimedOutKey] = useState<string | null>(null);
  const [pollEpoch, setPollEpoch] = useState(0);
  const pollStartRef = useRef<number | null>(null);
  const prevStatusRef = useRef<string | undefined>(undefined);
  const onTerminalRef = useRef(onTerminal);
  const keySignature = JSON.stringify(queryKey);

  useEffect(() => {
    onTerminalRef.current = onTerminal;
  }, [onTerminal]);

  useEffect(() => {
    pollStartRef.current = null;
    prevStatusRef.current = undefined;
  }, [keySignature, enabled]);

  const query = useQuery<TData>({
    queryKey,
    queryFn: ({ signal }) => queryFn(signal),
    enabled,
    staleTime: 0,
    retry: (failureCount, error) => {
      if (isNonRetryableHttpError(error)) {
        return false;
      }
      return failureCount < 1;
    },
    refetchInterval: (q) => {
      if (!enabled) {
        return false;
      }
      if (q.state.error && isNonRetryableHttpError(q.state.error)) {
        return false;
      }
      const status = q.state.data?.status;
      if (!isInProgressStatus(status)) {
        return false;
      }
      const now = Date.now();
      if (pollStartRef.current === null) {
        pollStartRef.current = now;
      }
      if (now - pollStartRef.current >= maxPollDurationMs) {
        return false;
      }
      return pollIntervalMs;
    },
  });

  const currentStatus = query.data?.status;
  const pollingTimedOut =
    enabled &&
    isInProgressStatus(currentStatus) &&
    timedOutKey === keySignature;

  useEffect(() => {
    if (!enabled || !isInProgressStatus(currentStatus)) {
      return;
    }
    if (pollStartRef.current === null) {
      pollStartRef.current = Date.now();
    }
    const elapsed = Date.now() - pollStartRef.current;
    const remaining = Math.max(0, maxPollDurationMs - elapsed);
    const timer = window.setTimeout(() => {
      setTimedOutKey(keySignature);
    }, remaining);
    return () => window.clearTimeout(timer);
  }, [enabled, currentStatus, maxPollDurationMs, keySignature, pollEpoch]);

  useEffect(() => {
    if (
      query.data &&
      isInProgressStatus(prevStatusRef.current) &&
      isTerminalStatus(currentStatus)
    ) {
      pollStartRef.current = null;
      onTerminalRef.current?.(query.data);
    }
    prevStatusRef.current = currentStatus;
  }, [query.data, currentStatus]);

  const { refetch } = query;
  const resetAndRefetch = useCallback(async () => {
    pollStartRef.current = Date.now();
    setTimedOutKey(null);
    setPollEpoch((epoch) => epoch + 1);
    return refetch();
  }, [refetch]);

  return {
    ...query,
    isPolling: enabled && isInProgressStatus(currentStatus) && !pollingTimedOut,
    pollingTimedOut,
    resetAndRefetch,
  };
}
