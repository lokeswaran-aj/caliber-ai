"use client";

import { InlineSpinner } from "@/components/inline-spinner";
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
import { useRouter } from "next/navigation";
import { type KeyboardEvent, useRef, useState } from "react";
import { DemoPresetBar } from "./demo-preset-bar";
import { JdSection } from "./jd-section";
import { ResumeSection } from "./resume-section";

const DURATION_OPTIONS = [
  { minutes: 15, hint: "3 topics" },
  { minutes: 20, hint: "3–4 topics" },
  { minutes: 30, hint: "4–5 topics" },
] as const;

export function InterviewSetupClient() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const radioRefs = useRef<Array<HTMLButtonElement | null>>([]);

  const [selectedResumeId, setSelectedResumeId] = useState<string | null>(null);
  const [selectedJdId, setSelectedJdId] = useState<string | null>(null);
  const [targetDurationMin, setTargetDurationMin] = useState<number>(15);
  const [generateError, setGenerateError] = useState<string | null>(null);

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
    selectedResumeId,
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
      ? resumes.find((r) => r.id === effectiveResumeId) ?? null
      : null);

  const effectiveJd =
    jdDetailQuery.data ??
    (effectiveJdId ? jds.find((j) => j.id === effectiveJdId) ?? null : null);

  const isResumeReady = effectiveResume?.status === "ready";
  const isJdReady = effectiveJd?.status === "ready";
  const canGenerate = Boolean(
    effectiveResume && effectiveJd && isResumeReady && isJdReady,
  );

  const createInterviewMutation = useMutation({
    mutationFn: () => {
      if (!effectiveResume || !effectiveJd) {
        throw new Error("Please select a ready resume and job description.");
      }
      return createInterview({
        resume_id: effectiveResume.id,
        job_description_id: effectiveJd.id,
        target_duration_min: targetDurationMin,
      });
    },
    onSuccess: (created) => {
      setGenerateError(null);
      queryClient.setQueryData(intakeQueryKeys.interview(created.id), created);
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.interviews(),
      });
      router.push(`/interviews/${created.id}`);
    },
    onError: (err) => {
      setGenerateError(getApiErrorMessage(err));
    },
  });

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
    <div className="space-y-8">
      <DemoPresetBar
        onApplied={(result) => {
          setGenerateError(null);
          setSelectedResumeId(result.resume.id);
          setSelectedJdId(result.job_description.id);
        }}
      />

      <div className="grid grid-cols-1 items-start gap-10 lg:grid-cols-12 lg:gap-12">
        <div className="space-y-10 lg:col-span-7">
          <ResumeSection
            selectedResumeId={selectedResumeId}
            onSelectResume={(id) => {
              setGenerateError(null);
              setSelectedResumeId(id);
            }}
          />

          <div className="border-t border-separator pt-10">
            <JdSection
              selectedJdId={selectedJdId}
              onSelectJd={(id) => {
                setGenerateError(null);
                setSelectedJdId(id);
              }}
            />
          </div>
        </div>

        <aside
          aria-labelledby="session-summary-heading"
          className="space-y-6 border-t border-separator pt-8 lg:sticky lg:top-24 lg:col-span-5 lg:border-l lg:border-t-0 lg:pl-10 lg:pt-0"
        >
          <div>
            <h2
              id="session-summary-heading"
              className="text-lg font-semibold tracking-tight text-foreground"
            >
              Session Summary
            </h2>
            <p className="mt-0.5 text-sm text-muted">
              Confirm your inputs and round length to generate the brief.
            </p>
          </div>

          <div className="divide-y divide-separator border-y border-separator">
            <div className="flex items-center justify-between gap-3 py-4">
              <div className="min-w-0">
                <p className="text-xs font-medium text-muted">Resume</p>
                <p className="mt-0.5 truncate text-sm font-medium text-foreground">
                  {effectiveResume
                    ? (effectiveResume.candidate_name ??
                      effectiveResume.original_filename ??
                      "Uploaded Resume")
                    : effectiveResumeId
                      ? "Loading resume…"
                      : "Not selected yet"}
                </p>
              </div>
              {effectiveResume ? (
                <StatusChip status={effectiveResume.status} size="sm" />
              ) : null}
            </div>

            <div className="flex items-center justify-between gap-3 py-4">
              <div className="min-w-0">
                <p className="text-xs font-medium text-muted">Target Role</p>
                <p className="mt-0.5 truncate text-sm font-medium text-foreground">
                  {effectiveJd
                    ? ([effectiveJd.role_title, effectiveJd.company_name]
                        .filter(Boolean)
                        .join(" — ") ||
                      effectiveJd.original_filename ||
                      "Job Description")
                    : effectiveJdId
                      ? "Loading role…"
                      : "Not selected yet"}
                </p>
              </div>
              {effectiveJd ? (
                <StatusChip status={effectiveJd.status} size="sm" />
              ) : null}
            </div>

            <div className="space-y-3 py-4">
              <p className="text-xs font-medium text-muted">Round Duration</p>
              <div
                role="radiogroup"
                aria-label="Target interview duration"
                className="grid grid-cols-3 divide-x divide-border overflow-hidden rounded-lg border border-border bg-surface"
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
                      className={`studio-interactive flex flex-col items-start px-3 py-2.5 text-left focus-visible:relative focus-visible:z-10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-focus ${
                        isActive
                          ? "bg-accent text-accent-foreground"
                          : "bg-surface text-foreground hover:bg-surface-secondary/70"
                      }`}
                    >
                      <span className="font-mono text-sm font-semibold tabular-nums">
                        {option.minutes} min
                      </span>
                      <span
                        className={`mt-0.5 text-[11px] leading-tight ${
                          isActive
                            ? "text-accent-foreground/85"
                            : "text-muted"
                        }`}
                      >
                        {option.hint}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>

          <div className="space-y-3">
            {generateError ? (
              <Alert status="danger" role="alert">
                <Alert.Indicator />
                <Alert.Content>
                  <Alert.Title>Could not start plan generation</Alert.Title>
                  <Alert.Description>{generateError}</Alert.Description>
                </Alert.Content>
              </Alert>
            ) : null}

            <Button
              variant="primary"
              fullWidth
              isDisabled={!canGenerate || createInterviewMutation.isPending}
              isPending={createInterviewMutation.isPending}
              onPress={() => {
                setGenerateError(null);
                createInterviewMutation.mutate();
              }}
              className="rounded-lg"
            >
              {({ isPending }) => (
                <>
                  {isPending ? <InlineSpinner /> : null}
                  {isPending
                    ? "Building interview plan…"
                    : "Generate Interview Plan"}
                </>
              )}
            </Button>

            <p className="text-xs leading-relaxed text-muted">
              {canGenerate
                ? "Both documents are ready. We will assemble a time-boxed topic agenda tailored to your background."
                : "Select or finish extracting both a resume and a job description to generate your plan."}
            </p>
          </div>
        </aside>
      </div>
    </div>
  );
}
