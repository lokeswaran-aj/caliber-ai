"use client";

import { InlineSpinner } from "@/components/inline-spinner";
import { SetupSteps } from "@/components/intake/setup-steps";
import { StatusChip } from "@/components/intake/status-chip";
import { getApiErrorMessage } from "@/lib/api-client";
import {
  createInterview,
  getJobDescription,
  getListPollInterval,
  getResume,
  intakeQueryKeys,
  listJobDescriptions,
  listResumes,
  resolveEffectiveSelectionId,
} from "@/lib/intake-api";
import { Alert, Button } from "@heroui/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type KeyboardEvent, useRef, useState } from "react";
import { JdSection } from "./jd-section";

/** Topic counts match what the interviewer covers at each length. */
const DURATION_OPTIONS = [
  { minutes: 15, topics: 3 },
  { minutes: 20, topics: 4 },
  { minutes: 30, topics: 5 },
] as const;

export interface InterviewSetupClientProps {
  initialResumeId?: string | null;
  initialJdId?: string | null;
  initialDuration?: number;
}

export function InterviewSetupClient({
  initialResumeId = null,
  initialJdId = null,
  initialDuration = 15,
}: InterviewSetupClientProps) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const radioRefs = useRef<Array<HTMLButtonElement | null>>([]);

  const [selectedJdId, setSelectedJdId] = useState<string | null>(initialJdId);
  const [targetDurationMin, setTargetDurationMin] =
    useState<number>(initialDuration);
  const [createError, setCreateError] = useState<string | null>(null);

  const resumesQuery = useQuery({
    queryKey: intakeQueryKeys.resumes(),
    queryFn: ({ signal }) => listResumes(signal),
    refetchInterval: getListPollInterval,
  });
  const jdsQuery = useQuery({
    queryKey: intakeQueryKeys.jobDescriptions(),
    queryFn: ({ signal }) => listJobDescriptions(signal),
    refetchInterval: getListPollInterval,
  });

  const resumes = resumesQuery.data ?? [];
  const jds = jdsQuery.data ?? [];

  const effectiveResumeId = resolveEffectiveSelectionId(
    initialResumeId,
    resumes,
  );
  const effectiveJdId = resolveEffectiveSelectionId(selectedJdId, jds);

  const resumeDetailQuery = useQuery({
    queryKey: effectiveResumeId
      ? intakeQueryKeys.resume(effectiveResumeId)
      : ["resumes", "none"],
    queryFn: ({ signal }) => getResume(effectiveResumeId!, signal),
    enabled: Boolean(effectiveResumeId),
  });
  const jdDetailQuery = useQuery({
    queryKey: effectiveJdId
      ? intakeQueryKeys.jobDescription(effectiveJdId)
      : ["job-descriptions", "none"],
    queryFn: ({ signal }) => getJobDescription(effectiveJdId!, signal),
    enabled: Boolean(effectiveJdId),
  });

  const effectiveResume =
    resumeDetailQuery.data ??
    (effectiveResumeId
      ? (resumes.find((r) => r.id === effectiveResumeId) ?? null)
      : null);

  const effectiveJd =
    jdDetailQuery.data ??
    (effectiveJdId ? (jds.find((j) => j.id === effectiveJdId) ?? null) : null);

  const isResumeReady = effectiveResume?.status === "ready";
  const isJdReady = effectiveJd?.status === "ready";
  const canContinue = Boolean(
    effectiveResume && effectiveJd && isResumeReady && isJdReady,
  );

  const createInterviewMutation = useMutation({
    mutationFn: () => {
      if (!effectiveResume || !effectiveJd) {
        throw new Error("Select a ready resume and job description first.");
      }
      return createInterview({
        resume_id: effectiveResume.id,
        job_description_id: effectiveJd.id,
        target_duration_min: targetDurationMin,
      });
    },
    onSuccess: (created) => {
      setCreateError(null);
      queryClient.setQueryData(intakeQueryKeys.interview(created.id), created);
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.interviews(),
      });
      router.push(`/interviews/${created.id}`);
    },
    onError: (err) => {
      setCreateError(getApiErrorMessage(err));
    },
  });

  const topicCount =
    DURATION_OPTIONS.find((option) => option.minutes === targetDurationMin)
      ?.topics ?? DURATION_OPTIONS[0].topics;

  const resumeLabel = effectiveResume
    ? (effectiveResume.candidate_name ??
      effectiveResume.original_filename ??
      "Uploaded resume")
    : resumesQuery.isPending
      ? "Loading…"
      : "No resume selected";

  const handleDurationKeyDown = (
    event: KeyboardEvent<HTMLButtonElement>,
    index: number,
  ) => {
    let nextIndex: number | null = null;
    if (event.key === "ArrowRight" || event.key === "ArrowDown") {
      nextIndex = (index + 1) % DURATION_OPTIONS.length;
    } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
      nextIndex =
        (index - 1 + DURATION_OPTIONS.length) % DURATION_OPTIONS.length;
    }
    if (nextIndex !== null) {
      event.preventDefault();
      setTargetDurationMin(DURATION_OPTIONS[nextIndex].minutes);
      radioRefs.current[nextIndex]?.focus();
    }
  };

  return (
    <div className="max-w-2xl space-y-5">
      <div className="space-y-2.5">
        <SetupSteps current="job" resumeHref="/interviews/new/resume" />
        <h1 className="text-xl font-semibold tracking-tight sm:text-2xl">
          Add the job description
        </h1>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 border-y border-separator py-2.5">
        <div className="min-w-0">
          <p className="text-xs text-muted">Resume</p>
          <div className="mt-0.5 flex flex-wrap items-center gap-2">
            <span className="truncate text-sm font-medium text-foreground">
              {resumeLabel}
            </span>
            {effectiveResume?.status && effectiveResume.status !== "ready" ? (
              <StatusChip status={effectiveResume.status} />
            ) : null}
          </div>
        </div>
        <Link
          href="/interviews/new/resume"
          className="keyboard-focus text-link rounded-sm text-xs font-medium text-muted hover:text-foreground"
        >
          Change resume
        </Link>
      </div>

      <JdSection
        selectedJdId={effectiveJdId}
        onSelectJd={(id) => {
          setCreateError(null);
          setSelectedJdId(id);
        }}
      />

      <section
        aria-labelledby="duration-heading"
        className="border-t border-separator pt-6"
      >
        <h2
          id="duration-heading"
          className="text-base font-semibold tracking-tight"
        >
          Interview length
        </h2>
        <p className="mt-1 text-sm text-muted">
          Choose how long you want this voice round to run.
        </p>

        <div
          role="radiogroup"
          aria-labelledby="duration-heading"
          className="mt-3 flex flex-wrap items-center gap-2"
        >
          {DURATION_OPTIONS.map((option, index) => {
            const isActive = targetDurationMin === option.minutes;
            return (
              <button
                key={option.minutes}
                ref={(el) => {
                  radioRefs.current[index] = el;
                }}
                type="button"
                role="radio"
                aria-checked={isActive}
                tabIndex={isActive ? 0 : -1}
                onClick={() => setTargetDurationMin(option.minutes)}
                onKeyDown={(e) => handleDurationKeyDown(e, index)}
                className={`keyboard-focus rounded-lg border px-3.5 py-2 text-sm font-medium tabular-nums transition-colors ${
                  isActive
                    ? "border-foreground bg-foreground text-background"
                    : "border-border bg-background text-foreground hover:bg-surface-secondary"
                }`}
              >
                {option.minutes} min
              </button>
            );
          })}
          <span aria-live="polite" className="ml-1 text-sm text-muted">
            About {topicCount} topics
          </span>
        </div>
      </section>

      {createError ? (
        <Alert status="danger" role="alert">
          <Alert.Indicator />
          <Alert.Content>
            <Alert.Title>Could not prepare your interview</Alert.Title>
            <Alert.Description>{createError}</Alert.Description>
          </Alert.Content>
        </Alert>
      ) : null}

      <div className="flex flex-col-reverse gap-3 border-t border-separator pt-5 sm:flex-row sm:items-center sm:justify-between">
        <Link
          href="/interviews/new/resume"
          className="keyboard-focus inline-flex min-h-9 items-center gap-1 self-start rounded-md text-sm text-muted transition-colors hover:text-foreground"
        >
          <svg
            aria-hidden="true"
            viewBox="0 0 16 16"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.75"
            className="size-4"
          >
            <path
              d="M10 3.5L5.5 8L10 12.5"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
          Back to resume
        </Link>

        <Button
          variant="primary"
          size="md"
          isPending={createInterviewMutation.isPending}
          isDisabled={!canContinue || createInterviewMutation.isPending}
          onPress={() => {
            setCreateError(null);
            createInterviewMutation.mutate();
          }}
          aria-describedby={canContinue ? undefined : "job-continue-hint"}
          className="font-medium"
        >
          {({ isPending }) => (
            <>
              {isPending ? <InlineSpinner /> : null}
              {isPending ? "Preparing interview…" : "Next: Mic & speaker check"}
            </>
          )}
        </Button>
      </div>

      {!canContinue ? (
        <p id="job-continue-hint" className="text-xs text-muted">
          {!isResumeReady
            ? "Go back and pick a ready resume first."
            : "Add or select a ready job description before continuing."}
        </p>
      ) : null}
    </div>
  );
}
