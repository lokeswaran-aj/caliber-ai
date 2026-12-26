import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { resolveDashboardHomeView } from "../dashboard-home-view.ts";

describe("resolveDashboardHomeView", () => {
  it("stays in loading until both interviews and resumes queries finish", () => {
    assert.equal(
      resolveDashboardHomeView({
        latchedOnboarding: false,
        interviewsPending: false,
        resumesPending: true,
        interviewsError: false,
        resumesError: false,
        interviewCount: 0,
        resumeCount: 0,
      }),
      "loading",
    );
  });

  it("shows first-time onboarding when a new account has zero interviews and zero resumes", () => {
    assert.equal(
      resolveDashboardHomeView({
        latchedOnboarding: false,
        interviewsPending: false,
        resumesPending: false,
        interviewsError: false,
        resumesError: false,
        interviewCount: 0,
        resumeCount: 0,
      }),
      "onboarding",
    );
  });

  it("stays in onboarding once latched even after a sample preset or PDF upload creates a resume", () => {
    assert.equal(
      resolveDashboardHomeView({
        latchedOnboarding: true,
        interviewsPending: false,
        resumesPending: false,
        interviewsError: false,
        resumesError: false,
        interviewCount: 0,
        resumeCount: 1,
      }),
      "onboarding",
    );
  });

  it("shows the returning-user dashboard on a fresh visit once a resume exists", () => {
    assert.equal(
      resolveDashboardHomeView({
        latchedOnboarding: false,
        interviewsPending: false,
        resumesPending: false,
        interviewsError: false,
        resumesError: false,
        interviewCount: 0,
        resumeCount: 1,
      }),
      "dashboard",
    );
  });

  it("falls back to dashboard when either initial query errors", () => {
    assert.equal(
      resolveDashboardHomeView({
        latchedOnboarding: false,
        interviewsPending: false,
        resumesPending: false,
        interviewsError: true,
        resumesError: false,
        interviewCount: 0,
        resumeCount: 0,
      }),
      "dashboard",
    );
  });
});
