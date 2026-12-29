import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  DEBRIEF_KEYBOARD_SEEK_STEP_SECONDS,
  DEBRIEF_MAX_POLL_MS,
  getNextDebriefRate,
  resolveDebriefStripViewState,
} from "../report-helpers.ts";

describe("getNextDebriefRate", () => {
  it("cycles cleanly through 1x -> 1.25x -> 1.5x -> 1x", () => {
    assert.equal(getNextDebriefRate(1), 1.25);
    assert.equal(getNextDebriefRate(1.25), 1.5);
    assert.equal(getNextDebriefRate(1.5), 1);
    assert.equal(getNextDebriefRate(2), 1);
  });
});

describe("SpokenDebriefStrip accessibility & polling constants", () => {
  it("uses 5-second keyboard seek steps matching the recording player", () => {
    assert.equal(DEBRIEF_KEYBOARD_SEEK_STEP_SECONDS, 5);
  });

  it("polls long enough to cover two worker attempts", () => {
    assert.ok(DEBRIEF_MAX_POLL_MS >= 5 * 60 * 1000);
  });
});

describe("resolveDebriefStripViewState", () => {
  it("returns ready only when status is ready and audio url exists", () => {
    assert.equal(
      resolveDebriefStripViewState({
        debriefStatus: "ready",
        hasDebriefAudio: true,
        debriefAudioUrl: "/api/interviews/abc/debrief/audio",
        isGeneratingRequest: false,
        requestError: null,
        pollingTimedOut: false,
      }),
      "ready",
    );

    assert.equal(
      resolveDebriefStripViewState({
        debriefStatus: "ready",
        hasDebriefAudio: false,
        debriefAudioUrl: null,
        isGeneratingRequest: false,
        requestError: null,
        pollingTimedOut: false,
      }),
      "idle",
    );
  });

  it("switches from pending to pending_timeout once polling times out", () => {
    assert.equal(
      resolveDebriefStripViewState({
        debriefStatus: "generating",
        hasDebriefAudio: false,
        debriefAudioUrl: null,
        isGeneratingRequest: false,
        requestError: null,
        pollingTimedOut: false,
      }),
      "pending",
    );

    assert.equal(
      resolveDebriefStripViewState({
        debriefStatus: "generating",
        hasDebriefAudio: false,
        debriefAudioUrl: null,
        isGeneratingRequest: false,
        requestError: null,
        pollingTimedOut: true,
      }),
      "pending_timeout",
    );

    // An active generate mutation shows the spinner rather than timeout state.
    assert.equal(
      resolveDebriefStripViewState({
        debriefStatus: "pending",
        hasDebriefAudio: false,
        debriefAudioUrl: null,
        isGeneratingRequest: true,
        requestError: null,
        pollingTimedOut: true,
      }),
      "pending",
    );
  });

  it("returns failed for server failure or client request error", () => {
    assert.equal(
      resolveDebriefStripViewState({
        debriefStatus: "failed",
        hasDebriefAudio: false,
        debriefAudioUrl: null,
        isGeneratingRequest: false,
        requestError: null,
        pollingTimedOut: false,
      }),
      "failed",
    );

    assert.equal(
      resolveDebriefStripViewState({
        debriefStatus: null,
        hasDebriefAudio: false,
        debriefAudioUrl: null,
        isGeneratingRequest: false,
        requestError: "Please wait 15 seconds before retrying.",
        pollingTimedOut: false,
      }),
      "failed",
    );
  });
});
