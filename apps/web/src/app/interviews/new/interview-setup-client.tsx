"use client";

import { StatusChip } from "@/components/intake/status-chip";
import { getApiErrorMessage } from "@/lib/api-client";
import {
  createInterview,
  intakeQueryKeys,
  listJobDescriptions,
  listResumes,
} from "@/lib/intake-api";
import { Alert, Button, Card, Spinner } from "@heroui/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { DemoPresetBar } from "./demo-preset-bar";
import { JdSection } from "./jd-section";
import { ResumeSection } from "./resume-section";

const DURATION_OPTIONS = [15, 20, 30] as const;

export function InterviewSetupClient() {
  const router = useRouter();
  const queryClient = useQueryClient();

  const [selectedResumeId, setSelectedResumeId] = useState<string | null>(null);
  const [selectedJdId, setSelectedJdId] = useState<string | null>(null);
  const [targetDurationMin, setTargetDurationMin] = useState<number>(15);
  const [generateError, setGenerateError] = useState<string | null>(null);

  // Shares cache with ResumeSection & JdSection (zero duplicate network requests).
  const resumesQuery = useQuery({
    queryKey: intakeQueryKeys.resumes(),
    queryFn: ({ signal }) => listResumes(signal),
  });
  const jdsQuery = useQuery({
    queryKey: intakeQueryKeys.jobDescriptions(),
    queryFn: ({ signal }) => listJobDescriptions(signal),
  });

  const resumes = resumesQuery.data ?? [];
  const jds = jdsQuery.data ?? [];

  const effectiveResume =
    (selectedResumeId
      ? resumes.find((r) => r.id === selectedResumeId)
      : undefined) ??
    resumes[0] ??
    null;

  const effectiveJd =
    (selectedJdId ? jds.find((j) => j.id === selectedJdId) : undefined) ??
    jds[0] ??
    null;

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

  return (
    <div className="space-y-6">
      <DemoPresetBar
        onApplied={(result) => {
          setGenerateError(null);
          setSelectedResumeId(result.resume.id);
          setSelectedJdId(result.job_description.id);
        }}
      />

      <ResumeSection
        selectedResumeId={selectedResumeId}
        onSelectResume={(id) => {
          setGenerateError(null);
          setSelectedResumeId(id);
        }}
      />

      <JdSection
        selectedJdId={selectedJdId}
        onSelectJd={(id) => {
          setGenerateError(null);
          setSelectedJdId(id);
        }}
      />

      <Card>
        <Card.Header>
          <Card.Title>Step 3 &mdash; Generate Tailored Interview Plan</Card.Title>
          <Card.Description>
            Choose your target interview duration and let Sarvam 105B craft a
            personalized topic sequence grounded in your resume and target role
          </Card.Description>
        </Card.Header>

        <Card.Content className="space-y-5">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="flex items-center justify-between gap-2 rounded-xl border border-separator bg-surface-secondary/50 px-3.5 py-2.5">
              <div className="min-w-0">
                <p className="text-xs font-medium text-muted">Selected Resume</p>
                <p className="mt-0.5 truncate text-sm font-medium text-foreground">
                  {effectiveResume
                    ? (effectiveResume.candidate_name ??
                      effectiveResume.original_filename ??
                      "Uploaded Resume")
                    : "None selected"}
                </p>
              </div>
              {effectiveResume ? (
                <StatusChip status={effectiveResume.status} size="sm" />
              ) : null}
            </div>

            <div className="flex items-center justify-between gap-2 rounded-xl border border-separator bg-surface-secondary/50 px-3.5 py-2.5">
              <div className="min-w-0">
                <p className="text-xs font-medium text-muted">
                  Selected Job Description
                </p>
                <p className="mt-0.5 truncate text-sm font-medium text-foreground">
                  {effectiveJd
                    ? ([effectiveJd.role_title, effectiveJd.company_name]
                        .filter(Boolean)
                        .join(" — ") ||
                      effectiveJd.original_filename ||
                      "Job Description")
                    : "None selected"}
                </p>
              </div>
              {effectiveJd ? (
                <StatusChip status={effectiveJd.status} size="sm" />
              ) : null}
            </div>
          </div>

          <div className="space-y-2">
            <p className="text-xs font-medium uppercase tracking-wider text-muted">
              Target Interview Duration
            </p>
            <div
              role="radiogroup"
              aria-label="Target interview duration"
              className="flex flex-wrap gap-2"
            >
              {DURATION_OPTIONS.map((minutes) => {
                const isActive = targetDurationMin === minutes;
                return (
                  <button
                    key={minutes}
                    type="button"
                    role="radio"
                    aria-checked={isActive}
                    onClick={() => setTargetDurationMin(minutes)}
                    className={`rounded-full border px-4 py-1.5 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent ${
                      isActive
                        ? "border-accent bg-accent text-accent-foreground"
                        : "border-separator bg-surface text-foreground hover:bg-surface-secondary"
                    }`}
                  >
                    {minutes} min
                  </button>
                );
              })}
            </div>
          </div>

          {generateError ? (
            <Alert status="danger" role="alert">
              <Alert.Indicator />
              <Alert.Content>
                <Alert.Title>Could not start plan generation</Alert.Title>
                <Alert.Description>{generateError}</Alert.Description>
              </Alert.Content>
            </Alert>
          ) : null}
        </Card.Content>

        <Card.Footer className="flex-wrap items-center justify-between gap-3 border-t border-separator pt-4">
          <p className="text-xs text-muted">
            {canGenerate
              ? "Both your resume and job description are ready."
              : "Select or finish extracting both a Resume and a Job Description to continue."}
          </p>
          <Button
            variant="primary"
            isDisabled={!canGenerate || createInterviewMutation.isPending}
            isPending={createInterviewMutation.isPending}
            onPress={() => {
              setGenerateError(null);
              createInterviewMutation.mutate();
            }}
          >
            {({ isPending }) => (
              <>
                {isPending ? <Spinner color="current" size="sm" /> : null}
                {isPending
                  ? "Starting plan generation..."
                  : "Generate Interview Plan"}
              </>
            )}
          </Button>
        </Card.Footer>
      </Card>
    </div>
  );
}
