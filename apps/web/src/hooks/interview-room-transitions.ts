export type RoomUiPhase =
  | "idle"
  | "entering_room"
  | "live"
  | "checking_disconnect"
  | "wrapping_up"
  | "duplicate_tab"
  | "start_failed";

export type DisconnectKind = "duplicate_identity" | "room_deleted" | "other";

export interface MinimalInterview {
  status: string;
  started_at: string | null;
}

export interface MinimalJoinResponse {
  server_url: string;
  participant_token: string;
  room_name: string;
  reconnect_grace_seconds: number;
  is_rejoin: boolean;
}

export function resolvePostDisconnectPhase(params: {
  freshStatus: string;
  disconnectKind: DisconnectKind;
}): RoomUiPhase {
  if (params.disconnectKind === "duplicate_identity") {
    return "duplicate_tab";
  }
  if (params.freshStatus === "completed") {
    return "idle";
  }
  if (params.freshStatus === "ready") {
    return "start_failed";
  }
  if (params.freshStatus === "in_progress") {
    return params.disconnectKind === "room_deleted" ? "wrapping_up" : "idle";
  }
  return "idle";
}

export type SafeRetryResult<TJoin extends MinimalJoinResponse> =
  | { outcome: "live"; join: TJoin }
  | { outcome: "completed" }
  | { outcome: "error"; message: string };

export async function runSafeRetryStartup<
  TJoin extends MinimalJoinResponse,
  TInterview extends MinimalInterview,
>(deps: {
  interviewId: string;
  endInterview: (
    interviewId: string,
    payload: { only_if_ready: true },
  ) => Promise<TInterview>;
  joinInterview: (
    interviewId: string,
    payload: {
      recording_consent_accepted?: boolean;
      recording_consent_version?: string;
    },
  ) => Promise<TJoin>;
  refreshInterview: () => Promise<TInterview>;
  getErrorCode: (error: unknown) => string | null;
  getErrorMessage: (error: unknown) => string;
}): Promise<SafeRetryResult<TJoin>> {
  const safeRefresh = async () => {
    try {
      await deps.refreshInterview();
    } catch {
      // Best-effort refresh; callers fall back to query state.
    }
  };

  try {
    await deps.endInterview(deps.interviewId, { only_if_ready: true });
  } catch (err) {
    const code = deps.getErrorCode(err);
    if (code === "INTERVIEW_IN_PROGRESS") {
      // The interview already started; never complete it from Retry — rejoin instead.
    } else if (code === "INTERVIEW_ALREADY_COMPLETED") {
      await safeRefresh();
      return { outcome: "completed" };
    } else {
      await safeRefresh();
      return { outcome: "error", message: deps.getErrorMessage(err) };
    }
  }

  try {
    const join = await deps.joinInterview(deps.interviewId, {});
    return { outcome: "live", join };
  } catch (err) {
    if (deps.getErrorCode(err) === "INTERVIEW_ALREADY_COMPLETED") {
      await safeRefresh();
      return { outcome: "completed" };
    }
    await safeRefresh();
    return { outcome: "error", message: deps.getErrorMessage(err) };
  }
}

export type SafeCancelResult<TInterview extends MinimalInterview> =
  | { outcome: "cancelled"; interview: TInterview }
  | { outcome: "rejoin"; interview: TInterview }
  | { outcome: "completed"; interview: TInterview }
  | { outcome: "error"; message: string };

export async function runSafeCancelStartup<
  TInterview extends MinimalInterview,
>(deps: {
  interviewId: string;
  endInterview: (
    interviewId: string,
    payload: { only_if_ready: true },
  ) => Promise<TInterview>;
  refreshInterview: () => Promise<TInterview>;
  getErrorCode: (error: unknown) => string | null;
  getErrorMessage: (error: unknown) => string;
}): Promise<SafeCancelResult<TInterview>> {
  try {
    const updated = await deps.endInterview(deps.interviewId, {
      only_if_ready: true,
    });
    return { outcome: "cancelled", interview: updated };
  } catch (err) {
    const code = deps.getErrorCode(err);
    if (code === "INTERVIEW_IN_PROGRESS") {
      // The interview is live — refresh so the UI shows the Fast Rejoin card
      // without ever marking the interview completed.
      try {
        const fresh = await deps.refreshInterview();
        return { outcome: "rejoin", interview: fresh };
      } catch (refreshErr) {
        return { outcome: "error", message: deps.getErrorMessage(refreshErr) };
      }
    }
    if (code === "INTERVIEW_ALREADY_COMPLETED") {
      try {
        const fresh = await deps.refreshInterview();
        return { outcome: "completed", interview: fresh };
      } catch (refreshErr) {
        return { outcome: "error", message: deps.getErrorMessage(refreshErr) };
      }
    }
    try {
      await deps.refreshInterview();
    } catch {
      // Best-effort refresh.
    }
    return { outcome: "error", message: deps.getErrorMessage(err) };
  }
}
