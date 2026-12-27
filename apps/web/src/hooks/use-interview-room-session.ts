"use client";

import {
  type DisconnectKind,
  resolvePostDisconnectPhase,
  type RoomUiPhase,
  runSafeCancelStartup,
  runSafeRetryStartup,
} from "@/hooks/interview-room-transitions";
import {
  loadSavedAudioDevices,
  type SavedAudioDevices,
} from "@/hooks/use-audio-devices";
import { usePollingResource } from "@/hooks/use-polling-resource";
import { getApiErrorCode, getApiErrorMessage } from "@/lib/api-client";
import {
  createInterview,
  deleteInterview,
  endInterview,
  getInterview,
  intakeQueryKeys,
  isInProgressStatus,
  joinInterview,
  type JoinInterviewResponse,
} from "@/lib/intake-api";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { DisconnectReason } from "livekit-client";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

const WRAPPING_UP_POLL_MS = 1_000;
const WRAPPING_UP_MAX_MS = 15_000;

export interface ActiveLiveSession {
  attemptKey: number;
  join: JoinInterviewResponse;
  devices: SavedAudioDevices;
  startedAtMs: number;
}

function classifyDisconnectReason(reason?: DisconnectReason): DisconnectKind {
  if (reason === DisconnectReason.DUPLICATE_IDENTITY) {
    return "duplicate_identity";
  }
  if (reason === DisconnectReason.ROOM_DELETED) {
    return "room_deleted";
  }
  return "other";
}

export function useInterviewRoomSession(interviewId: string) {
  const router = useRouter();
  const queryClient = useQueryClient();

  const [uiPhase, setUiPhase] = useState<RoomUiPhase>("idle");
  const [liveSession, setLiveSession] = useState<ActiveLiveSession | null>(
    null,
  );
  const [pendingDevices, setPendingDevices] =
    useState<SavedAudioDevices | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [joinError, setJoinError] = useState<string | null>(null);
  const [isRetryingStartup, setIsRetryingStartup] = useState(false);

  const attemptCounterRef = useRef(0);
  const activeAttemptKeyRef = useRef<number | null>(null);
  const enterTokenRef = useRef(0);
  const autoJoinTriggeredRef = useRef(false);

  const query = usePollingResource({
    queryKey: intakeQueryKeys.interview(interviewId),
    queryFn: (signal) => getInterview(interviewId, signal),
    enabled:
      Boolean(interviewId) &&
      (uiPhase === "idle" || uiPhase === "entering_room"),
    onTerminal: () => {
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.interviews(),
      });
    },
  });

  const interview = query.data;
  const interviewStatus = interview?.status;
  const interviewStartedAt = interview?.started_at ?? null;

  // Dedicated 1s wrapping-up poller (up to 15s, independent of usePollingResource)
  // falling back to idempotent POST /end if the agent hasn't closed the row yet.
  useEffect(() => {
    if (uiPhase !== "wrapping_up") {
      return;
    }
    let cancelled = false;
    const deadline = Date.now() + WRAPPING_UP_MAX_MS;

    const pollOnce = async () => {
      while (!cancelled && Date.now() < deadline) {
        try {
          const fresh = await getInterview(interviewId);
          if (cancelled) {
            return;
          }
          queryClient.setQueryData(
            intakeQueryKeys.interview(interviewId),
            fresh,
          );
          if (fresh.status === "completed") {
            void queryClient.invalidateQueries({
              queryKey: intakeQueryKeys.interviews(),
            });
            setUiPhase("idle");
            router.replace(`/interviews/${interviewId}/report`);
            return;
          }
        } catch {
          // Keep polling until deadline.
        }
        await new Promise<void>((resolve) => {
          window.setTimeout(resolve, WRAPPING_UP_POLL_MS);
        });
      }

      if (cancelled) {
        return;
      }

      try {
        const closed = await endInterview(interviewId);
        if (!cancelled) {
          queryClient.setQueryData(
            intakeQueryKeys.interview(interviewId),
            closed,
          );
          void queryClient.invalidateQueries({
            queryKey: intakeQueryKeys.interviews(),
          });
          if (closed.status === "completed") {
            setUiPhase("idle");
            router.replace(`/interviews/${interviewId}/report`);
            return;
          }
        }
      } catch (err) {
        if (!cancelled) {
          setActionError(getApiErrorMessage(err));
        }
      } finally {
        if (!cancelled) {
          setUiPhase("idle");
        }
      }
    };

    void pollOnce();
    return () => {
      cancelled = true;
    };
  }, [interviewId, queryClient, router, uiPhase]);

  const refreshInterviewFresh = useCallback(async () => {
    const fresh = await getInterview(interviewId);
    queryClient.setQueryData(intakeQueryKeys.interview(interviewId), fresh);
    void queryClient.invalidateQueries({
      queryKey: intakeQueryKeys.interviews(),
    });
    return fresh;
  }, [interviewId, queryClient]);

  const startLiveAttempt = useCallback(
    (join: JoinInterviewResponse, devices: SavedAudioDevices) => {
      attemptCounterRef.current += 1;
      const attemptKey = attemptCounterRef.current;
      activeAttemptKeyRef.current = attemptKey;
      const startedAtMs =
        join.is_rejoin && interviewStartedAt
          ? Date.parse(interviewStartedAt) || Date.now()
          : Date.now();
      setLiveSession({
        attemptKey,
        join,
        devices,
        startedAtMs,
      });
      setUiPhase("live");
    },
    [interviewStartedAt],
  );

  const joinMutation = useMutation({
    mutationFn: async (params: {
      devices: SavedAudioDevices;
      enterToken: number;
    }) => {
      const join = await joinInterview(interviewId, {});
      return { join, devices: params.devices, enterToken: params.enterToken };
    },
    onSuccess: ({ join, devices, enterToken }) => {
      if (enterToken !== enterTokenRef.current) {
        return;
      }
      autoJoinTriggeredRef.current = false;
      setPendingDevices(null);
      setJoinError(null);
      setActionError(null);
      startLiveAttempt(join, devices);
    },
    onError: async (err, variables) => {
      if (variables.enterToken !== enterTokenRef.current) {
        return;
      }
      autoJoinTriggeredRef.current = false;
      setPendingDevices(null);
      if (getApiErrorCode(err) === "INTERVIEW_ALREADY_COMPLETED") {
        setJoinError(null);
        try {
          await refreshInterviewFresh();
        } catch {
          // Handled by query state.
        }
        setUiPhase("idle");
        return;
      }
      setJoinError(getApiErrorMessage(err));
      setUiPhase("idle");
    },
  });

  const { mutate: triggerJoin } = joinMutation;

  const enterRoom = useCallback(
    (devices: SavedAudioDevices) => {
      enterTokenRef.current += 1;
      const enterToken = enterTokenRef.current;
      setJoinError(null);
      setActionError(null);
      setPendingDevices(devices);
      setUiPhase("entering_room");

      if (
        interviewStatus === "ready" ||
        interviewStatus === "in_progress"
      ) {
        autoJoinTriggeredRef.current = true;
        triggerJoin({ devices, enterToken });
      } else {
        autoJoinTriggeredRef.current = false;
      }
    },
    [interviewStatus, triggerJoin],
  );

  const cancelEnteringRoom = useCallback(() => {
    enterTokenRef.current += 1;
    autoJoinTriggeredRef.current = false;
    setPendingDevices(null);
    setUiPhase("idle");
  }, []);

  // While on the full-viewport entering screen, auto-join as soon as background
  // plan generation flips status to ready (or return to idle if failed/completed).
  useEffect(() => {
    if (uiPhase !== "entering_room") {
      return;
    }

    if (interviewStatus === "failed" || interviewStatus === "completed") {
      const timer = window.setTimeout(() => {
        autoJoinTriggeredRef.current = false;
        setPendingDevices(null);
        setUiPhase("idle");
      }, 0);
      return () => window.clearTimeout(timer);
    }

    if (
      (interviewStatus === "ready" || interviewStatus === "in_progress") &&
      pendingDevices &&
      !autoJoinTriggeredRef.current
    ) {
      autoJoinTriggeredRef.current = true;
      triggerJoin({
        devices: pendingDevices,
        enterToken: enterTokenRef.current,
      });
    }
  }, [interviewStatus, pendingDevices, triggerJoin, uiPhase]);

  const endMutation = useMutation({
    mutationFn: () => endInterview(interviewId),
    onSuccess: (updated) => {
      queryClient.setQueryData(intakeQueryKeys.interview(interviewId), updated);
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.interviews(),
      });
      activeAttemptKeyRef.current = null;
      setLiveSession(null);
      setActionError(null);
      setUiPhase("idle");
      if (updated.status === "completed") {
        router.replace(`/interviews/${interviewId}/report`);
      }
    },
    onError: (err) => {
      setActionError(getApiErrorMessage(err));
      activeAttemptKeyRef.current = null;
      setLiveSession(null);
      setUiPhase("wrapping_up");
    },
  });

  const retryPlanMutation = useMutation({
    mutationFn: () => {
      if (!interview?.resume_id || !interview?.job_description_id) {
        throw new Error(
          "The linked resume or job description is no longer available.",
        );
      }
      return createInterview({
        resume_id: interview.resume_id,
        job_description_id: interview.job_description_id,
        target_duration_min: interview.target_duration_min,
      });
    },
    onSuccess: (created) => {
      setActionError(null);
      queryClient.setQueryData(intakeQueryKeys.interview(created.id), created);
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.interviews(),
      });
      router.push(`/interviews/${created.id}`);
    },
    onError: (err) => {
      setActionError(getApiErrorMessage(err));
    },
  });

  const deleteMutation = useMutation({
    mutationFn: () => deleteInterview(interviewId),
    onSuccess: () => {
      queryClient.removeQueries({
        queryKey: intakeQueryKeys.interview(interviewId),
      });
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.interviews(),
      });
      router.push("/dashboard");
    },
    onError: (err) => {
      setActionError(getApiErrorMessage(err));
    },
  });

  const handleConfirmEnd = useCallback(() => {
    activeAttemptKeyRef.current = null;
    endMutation.mutate();
  }, [endMutation]);

  const handleCancelStartup = useCallback(async () => {
    activeAttemptKeyRef.current = null;
    const result = await runSafeCancelStartup({
      interviewId,
      endInterview,
      refreshInterview: refreshInterviewFresh,
      getErrorCode: getApiErrorCode,
      getErrorMessage: getApiErrorMessage,
    });

    if (result.outcome === "cancelled") {
      queryClient.setQueryData(
        intakeQueryKeys.interview(interviewId),
        result.interview,
      );
      setActionError(null);
    } else if (result.outcome === "rejoin" || result.outcome === "completed") {
      setActionError(null);
    } else {
      setActionError(result.message);
    }

    setLiveSession(null);
    setUiPhase("idle");
  }, [interviewId, queryClient, refreshInterviewFresh]);

  const handleRetryStartup = useCallback(async () => {
    setIsRetryingStartup(true);
    const currentDevices = liveSession?.devices ?? loadSavedAudioDevices();
    activeAttemptKeyRef.current = null;

    const result = await runSafeRetryStartup({
      interviewId,
      endInterview,
      joinInterview,
      refreshInterview: refreshInterviewFresh,
      getErrorCode: getApiErrorCode,
      getErrorMessage: getApiErrorMessage,
    });

    if (result.outcome === "live") {
      setJoinError(null);
      setActionError(null);
      startLiveAttempt(result.join, currentDevices);
    } else if (result.outcome === "completed") {
      setJoinError(null);
      setLiveSession(null);
      setUiPhase("idle");
    } else {
      setJoinError(result.message);
      setLiveSession(null);
      setUiPhase("idle");
    }

    setIsRetryingStartup(false);
  }, [
    interviewId,
    liveSession?.devices,
    refreshInterviewFresh,
    startLiveAttempt,
  ]);

  const handleRoomDisconnected = useCallback(
    async (attemptKey: number, reason?: DisconnectReason) => {
      if (activeAttemptKeyRef.current !== attemptKey) {
        return;
      }
      activeAttemptKeyRef.current = null;
      setLiveSession(null);

      const disconnectKind = classifyDisconnectReason(reason);
      if (disconnectKind === "duplicate_identity") {
        setUiPhase("duplicate_tab");
        return;
      }

      setUiPhase("checking_disconnect");
      try {
        const fresh = await refreshInterviewFresh();
        if (fresh.status === "completed") {
          setUiPhase("idle");
          router.replace(`/interviews/${interviewId}/report`);
          return;
        }
        setUiPhase(
          resolvePostDisconnectPhase({
            freshStatus: fresh.status,
            disconnectKind,
          }),
        );
      } catch (err) {
        setActionError(getApiErrorMessage(err));
        setUiPhase("idle");
      }
    },
    [interviewId, refreshInterviewFresh, router],
  );

  return {
    query,
    interview,
    isPreparingInterview: isInProgressStatus(interviewStatus),
    uiPhase,
    setUiPhase,
    liveSession,
    actionError,
    setActionError,
    joinError,
    setJoinError,
    isRetryingStartup,
    joinMutation,
    enterRoom,
    cancelEnteringRoom,
    endMutation,
    retryPlanMutation,
    deleteMutation,
    refreshInterviewFresh,
    handleConfirmEnd,
    handleCancelStartup,
    handleRetryStartup,
    handleRoomDisconnected,
  };
}
