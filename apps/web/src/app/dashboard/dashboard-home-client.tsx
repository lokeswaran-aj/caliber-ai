"use client";

import { ResumeStepClient } from "@/app/interviews/new/resume/resume-step-client";
import {
  getListPollInterval,
  intakeQueryKeys,
  listInterviews,
  listResumes,
} from "@/lib/intake-api";
import { Skeleton } from "@heroui/react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { resolveDashboardHomeView } from "./dashboard-home-view";
import { MemoryProgressSection } from "./memory-progress-section";
import { RecentInterviewsCard } from "./recent-interviews-card";

export function DashboardHomeClient() {
  const [latchedOnboarding, setLatchedOnboarding] = useState(false);

  const interviewsQuery = useQuery({
    queryKey: intakeQueryKeys.interviews(),
    queryFn: ({ signal }) => listInterviews(signal),
    refetchInterval: getListPollInterval,
  });

  const resumesQuery = useQuery({
    queryKey: intakeQueryKeys.resumes(),
    queryFn: ({ signal }) => listResumes(signal),
    refetchInterval: getListPollInterval,
  });

  const interviews = interviewsQuery.data ?? [];
  const resumes = resumesQuery.data ?? [];
  const view = resolveDashboardHomeView({
    latchedOnboarding,
    interviewsPending: interviewsQuery.isPending,
    resumesPending: resumesQuery.isPending,
    interviewsError: interviewsQuery.isError,
    resumesError: resumesQuery.isError,
    interviewCount: interviews.length,
    resumeCount: resumes.length,
  });

  // Once a brand-new user enters first-time onboarding on /dashboard, keep them
  // in the resume step after uploading a PDF or applying a quick sample instead
  // of unmounting mid-flow when resumes.length flips from 0 to 1.
  if (view === "onboarding" && !latchedOnboarding) {
    setLatchedOnboarding(true);
  }

  if (view === "loading") {
    return (
      <div
        role="status"
        aria-busy="true"
        aria-label="Loading your dashboard"
        className="space-y-8"
      >
        <Skeleton className="h-24 w-full rounded-xl" />
        <div className="space-y-3">
          <Skeleton className="h-5 w-40 rounded-md" />
          <Skeleton className="h-12 w-full rounded-md" />
          <Skeleton className="h-12 w-full rounded-md" />
        </div>
      </div>
    );
  }

  if (view === "onboarding") {
    return (
      <ResumeStepClient
        heading="Upload your resume"
        subtitle="Upload your resume PDF to get started with your first mock interview."
      />
    );
  }

  return (
    <div className="space-y-10">
      <section
        aria-labelledby="start-interview-banner-heading"
        className="flex flex-col justify-between gap-4 rounded-xl bg-surface-secondary/70 px-6 py-5 sm:flex-row sm:items-center"
      >
        <div className="min-w-0">
          <h1
            id="start-interview-banner-heading"
            className="text-lg font-semibold tracking-tight sm:text-xl"
          >
            Start a new interview
          </h1>
          <p className="mt-1 text-sm text-muted">
            Pick a resume, add a job description, and check your mic and speaker
            before starting.
          </p>
        </div>

        <Link
          href="/interviews/new/resume"
          className="keyboard-focus pressable inline-flex h-10 shrink-0 items-center justify-center rounded-lg bg-accent px-4 text-sm font-medium text-accent-foreground transition-opacity hover:opacity-90"
        >
          Start a new interview
        </Link>
      </section>

      <MemoryProgressSection />

      <RecentInterviewsCard />
    </div>
  );
}
