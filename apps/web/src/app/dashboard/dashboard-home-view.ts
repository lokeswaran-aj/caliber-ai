export type DashboardHomeView = "loading" | "onboarding" | "dashboard";

export function resolveDashboardHomeView(params: {
  latchedOnboarding: boolean;
  interviewsPending: boolean;
  resumesPending: boolean;
  interviewsError: boolean;
  resumesError: boolean;
  interviewCount: number;
  resumeCount: number;
}): DashboardHomeView {
  if (params.latchedOnboarding) {
    return "onboarding";
  }
  if (params.interviewsPending || params.resumesPending) {
    return "loading";
  }
  if (
    !params.interviewsError &&
    !params.resumesError &&
    params.interviewCount === 0 &&
    params.resumeCount === 0
  ) {
    return "onboarding";
  }
  return "dashboard";
}
