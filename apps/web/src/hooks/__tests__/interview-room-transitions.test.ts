import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  type MinimalInterview,
  type MinimalJoinResponse,
  resolvePostDisconnectPhase,
  runSafeCancelStartup,
  runSafeRetryStartup,
} from "../interview-room-transitions.ts";

class FakeApiError extends Error {
  code: string;
  constructor(code: string, message: string) {
    super(message);
    this.code = code;
  }
}

const getErrorCode = (err: unknown): string | null =>
  err instanceof FakeApiError ? err.code : null;
const getErrorMessage = (err: unknown): string =>
  err instanceof Error ? err.message : "unknown error";

const makeJoin = (
  overrides: Partial<MinimalJoinResponse> = {},
): MinimalJoinResponse => ({
  server_url: "wss://example.livekit.cloud",
  participant_token: "tok-123",
  room_name: "interview-abc-nonce1",
  reconnect_grace_seconds: 60,
  is_rejoin: false,
  ...overrides,
});

describe("resolvePostDisconnectPhase", () => {
  it("routes duplicate identity directly to duplicate_tab", () => {
    assert.equal(
      resolvePostDisconnectPhase({
        freshStatus: "in_progress",
        disconnectKind: "duplicate_identity",
      }),
      "duplicate_tab",
    );
  });

  it("routes completed interview to idle (Complete view)", () => {
    assert.equal(
      resolvePostDisconnectPhase({
        freshStatus: "completed",
        disconnectKind: "room_deleted",
      }),
      "idle",
    );
  });

  it("routes ready interview after disconnect to start_failed", () => {
    assert.equal(
      resolvePostDisconnectPhase({
        freshStatus: "ready",
        disconnectKind: "room_deleted",
      }),
      "start_failed",
    );
  });

  it("routes in_progress + ROOM_DELETED to wrapping_up", () => {
    assert.equal(
      resolvePostDisconnectPhase({
        freshStatus: "in_progress",
        disconnectKind: "room_deleted",
      }),
      "wrapping_up",
    );
  });

  it("routes in_progress + unexpected drop to idle (Fast Rejoin)", () => {
    assert.equal(
      resolvePostDisconnectPhase({
        freshStatus: "in_progress",
        disconnectKind: "other",
      }),
      "idle",
    );
  });
});

describe("runSafeRetryStartup", () => {
  it("rejoins an in_progress interview on 409 INTERVIEW_IN_PROGRESS instead of completing it", async () => {
    const endPayloads: Array<{ only_if_ready: true }> = [];
    const joinPayloads: Array<Record<string, unknown>> = [];
    const rejoinResponse = makeJoin({ is_rejoin: true });

    const result = await runSafeRetryStartup({
      interviewId: "int-1",
      endInterview: async (_id, payload) => {
        endPayloads.push(payload);
        throw new FakeApiError(
          "INTERVIEW_IN_PROGRESS",
          "Interview is already in progress.",
        );
      },
      joinInterview: async (_id, payload) => {
        joinPayloads.push(payload);
        return rejoinResponse;
      },
      refreshInterview: async () => ({
        status: "in_progress",
        started_at: "2026-04-01T12:00:00Z",
      }),
      getErrorCode,
      getErrorMessage,
    });

    assert.deepEqual(endPayloads, [{ only_if_ready: true }]);
    assert.deepEqual(joinPayloads, [{}]);
    assert.deepEqual(result, { outcome: "live", join: rejoinResponse });
  });

  it("resets a ready interview and mints a fresh room on retry", async () => {
    const endPayloads: Array<{ only_if_ready: true }> = [];
    const joinPayloads: Array<Record<string, unknown>> = [];
    const freshJoin = makeJoin({
      room_name: "interview-int-1-fresh",
      is_rejoin: false,
    });

    const result = await runSafeRetryStartup({
      interviewId: "int-1",
      endInterview: async (_id, payload) => {
        endPayloads.push(payload);
        return { status: "ready", started_at: null };
      },
      joinInterview: async (_id, payload) => {
        joinPayloads.push(payload);
        return freshJoin;
      },
      refreshInterview: async () => ({ status: "ready", started_at: null }),
      getErrorCode,
      getErrorMessage,
    });

    assert.deepEqual(endPayloads, [{ only_if_ready: true }]);
    assert.deepEqual(joinPayloads, [{}]);
    assert.deepEqual(result, { outcome: "live", join: freshJoin });
  });

  it("refreshes and returns completed if the interview finished during retry", async () => {
    let refreshed = false;

    const result = await runSafeRetryStartup({
      interviewId: "int-1",
      endInterview: async () => {
        throw new FakeApiError(
          "INTERVIEW_IN_PROGRESS",
          "Interview is already in progress.",
        );
      },
      joinInterview: async () => {
        throw new FakeApiError(
          "INTERVIEW_ALREADY_COMPLETED",
          "Interview is already completed.",
        );
      },
      refreshInterview: async () => {
        refreshed = true;
        return {
          status: "completed",
          started_at: "2026-04-01T12:00:00Z",
        };
      },
      getErrorCode,
      getErrorMessage,
    });

    assert.equal(refreshed, true);
    assert.deepEqual(result, { outcome: "completed" });
  });
});

describe("runSafeCancelStartup", () => {
  it("never completes an in_progress interview and instead refreshes for Fast Rejoin", async () => {
    const endPayloads: Array<{ only_if_ready: true }> = [];
    const liveRow: MinimalInterview = {
      status: "in_progress",
      started_at: "2026-04-01T12:00:00Z",
    };

    const result = await runSafeCancelStartup({
      interviewId: "int-2",
      endInterview: async (_id, payload) => {
        endPayloads.push(payload);
        throw new FakeApiError(
          "INTERVIEW_IN_PROGRESS",
          "Interview is already in progress.",
        );
      },
      refreshInterview: async () => liveRow,
      getErrorCode,
      getErrorMessage,
    });

    assert.deepEqual(endPayloads, [{ only_if_ready: true }]);
    assert.deepEqual(result, { outcome: "rejoin", interview: liveRow });
  });

  it("cancels a ready interview back to ready lobby cleanly", async () => {
    const readyRow: MinimalInterview = { status: "ready", started_at: null };

    const result = await runSafeCancelStartup({
      interviewId: "int-2",
      endInterview: async (_id, payload) => {
        assert.deepEqual(payload, { only_if_ready: true });
        return readyRow;
      },
      refreshInterview: async () => readyRow,
      getErrorCode,
      getErrorMessage,
    });

    assert.deepEqual(result, { outcome: "cancelled", interview: readyRow });
  });
});
