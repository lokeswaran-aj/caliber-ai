"use client";

import { DemoPresetBar } from "@/app/interviews/new/demo-preset-bar";
import { ResumeSection } from "@/app/interviews/new/resume-section";
import { SetupSteps } from "@/components/intake/setup-steps";
import { StatusChip } from "@/components/intake/status-chip";
import {
  getListPollInterval,
  getResume,
  intakeQueryKeys,
  listResumes,
  resolveEffectiveSelectionId,
} from "@/lib/intake-api";
import { Button } from "@heroui/react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

export interface ResumeStepClientProps {
  showSteps?: boolean;
  backHref?: string;
  heading?: string;
  subtitle?: string;
}

export function ResumeStepClient({
  showSteps = false,
  backHref,
  heading = "Choose your resume",
  subtitle = "Upload a resume PDF or pick one you uploaded earlier.",
}: ResumeStepClientProps) {
  const router = useRouter();
  const [selectedResumeId, setSelectedResumeId] = useState<string | null>(null);
  const [presetJdId, setPresetJdId] = useState<string | null>(null);

  const resumesQuery = useQuery({
    queryKey: intakeQueryKeys.resumes(),
    queryFn: ({ signal }) => listResumes(signal),
    refetchInterval: getListPollInterval,
  });

  const resumes = resumesQuery.data ?? [];
  const effectiveResumeId = resolveEffectiveSelectionId(
    selectedResumeId,
    resumes,
  );

  const resumeDetailQuery = useQuery({
    queryKey: effectiveResumeId
      ? intakeQueryKeys.resume(effectiveResumeId)
      : ["resumes", "none"],
    queryFn: ({ signal }) => getResume(effectiveResumeId!, signal),
    enabled: Boolean(effectiveResumeId),
  });

  const effectiveResume =
    resumeDetailQuery.data ??
    (effectiveResumeId
      ? (resumes.find((r) => r.id === effectiveResumeId) ?? null)
      : null);

  const isResumeReady = effectiveResume?.status === "ready";
  const resumeLabel = effectiveResume
    ? (effectiveResume.candidate_name ??
      effectiveResume.original_filename ??
      "Uploaded resume")
    : effectiveResumeId
      ? "Loading…"
      : "None selected";

  const handleContinue = () => {
    if (!effectiveResume || !isResumeReady) {
      return;
    }
    const params = new URLSearchParams({ resumeId: effectiveResume.id });
    if (presetJdId) {
      params.set("jdId", presetJdId);
    }
    router.push(`/interviews/new?${params.toString()}`);
  };

  return (
    <section
      aria-labelledby="resume-step-heading"
      className="max-w-2xl space-y-5"
    >
      <div className="space-y-3">
        {showSteps ? <SetupSteps current="resume" /> : null}
        <div>
          <h1
            id="resume-step-heading"
            className="text-xl font-semibold tracking-tight sm:text-2xl"
          >
            {heading}
          </h1>
          <p className="mt-1 text-sm text-muted">{subtitle}</p>
        </div>
        <DemoPresetBar
          onApplied={(result) => {
            setSelectedResumeId(result.resume.id);
            setPresetJdId(result.job_description.id);
          }}
        />
      </div>

      <ResumeSection
        hideHeading
        selectedResumeId={selectedResumeId}
        onSelectResume={(id) => {
          setSelectedResumeId(id);
          setPresetJdId(null);
        }}
      />

      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-separator pt-4">
        <div className="min-w-0">
          <p className="text-xs text-muted">Selected resume</p>
          <div className="mt-0.5 flex flex-wrap items-center gap-2">
            <span className="truncate text-sm font-medium text-foreground">
              {resumeLabel}
            </span>
            {effectiveResume?.status && effectiveResume.status !== "ready" ? (
              <StatusChip status={effectiveResume.status} />
            ) : null}
          </div>
        </div>
      </div>

      <div className="flex flex-col-reverse gap-3 border-t border-separator pt-5 sm:flex-row sm:items-center sm:justify-between">
        {backHref ? (
          <Link
            href={backHref}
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
            Back to dashboard
          </Link>
        ) : (
          <div />
        )}

        <Button
          variant="primary"
          size="md"
          isDisabled={!isResumeReady}
          onPress={handleContinue}
          aria-describedby={isResumeReady ? undefined : "resume-continue-hint"}
          className="shrink-0 font-medium"
        >
          Next: Job description
        </Button>
      </div>

      {!isResumeReady ? (
        <p id="resume-continue-hint" className="text-xs text-muted">
          Upload a resume PDF or wait for your selected resume to finish reading
          before continuing.
        </p>
      ) : null}
    </section>
  );
}
