"use client";

import { ConfirmDeleteButton } from "@/components/intake/confirm-delete-button";
import { StatusChip } from "@/components/intake/status-chip";
import { usePollingResource } from "@/hooks/use-polling-resource";
import { getApiErrorMessage } from "@/lib/api-client";
import {
  createInterview,
  deleteInterview,
  getInterview,
  intakeQueryKeys,
  type InterviewBrief,
  isInProgressStatus,
  type TopicCategory,
} from "@/lib/intake-api";
import {
  Alert,
  Button,
  Card,
  Chip,
  Separator,
  Skeleton,
  Spinner,
} from "@heroui/react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

const CATEGORY_META: Record<
  TopicCategory,
  { label: string; color: "accent" | "default" | "success" | "warning" }
> = {
  resume_deep_dive: { label: "Resume Deep Dive", color: "accent" },
  jd_technical: { label: "Role Technical", color: "default" },
  memory_probe: { label: "Past Mistake Probe", color: "success" },
};

function InterviewBriefView({ brief }: { brief: InterviewBrief }) {
  return (
    <div className="space-y-6">
      <section aria-labelledby="brief-overview-heading" className="space-y-4">
        <h2 id="brief-overview-heading" className="sr-only">
          Candidate and Role Overview
        </h2>
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <Card>
            <Card.Header>
              <Card.Title>Candidate Profile</Card.Title>
              <Card.Description>{brief.candidate_name}</Card.Description>
            </Card.Header>
            <Card.Content>
              <p className="text-sm leading-relaxed text-foreground/90">
                {brief.candidate_summary}
              </p>
            </Card.Content>
          </Card>

          <Card>
            <Card.Header>
              <Card.Title>Role &amp; Company Context</Card.Title>
              <Card.Description>
                {brief.role_title} &middot; {brief.target_duration_min} min target
              </Card.Description>
            </Card.Header>
            <Card.Content>
              <p className="text-sm leading-relaxed text-foreground/90">
                {brief.company_context}
              </p>
            </Card.Content>
          </Card>
        </div>
      </section>

      {brief.keyterms.length > 0 ? (
        <Card variant="secondary">
          <Card.Header className="flex-row flex-wrap items-center justify-between gap-2">
            <div>
              <Card.Title>Domain Keyterms ({brief.keyterms.length})</Card.Title>
              <Card.Description>
                Passed to Sarvam speech recognition (saaras:v4) for accurate
                technical transcription
              </Card.Description>
            </div>
          </Card.Header>
          <Card.Content>
            <div className="flex flex-wrap gap-1.5">
              {brief.keyterms.map((term, idx) => (
                <Chip
                  key={`${term}-${idx}`}
                  color="default"
                  variant="secondary"
                  size="sm"
                >
                  {term}
                </Chip>
              ))}
            </div>
          </Card.Content>
        </Card>
      ) : null}

      <section aria-labelledby="topics-heading" className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2
            id="topics-heading"
            className="text-sm font-medium uppercase tracking-wider text-muted"
          >
            Interview Topic Sequence ({brief.topics.length} topics &middot;{" "}
            {brief.topics.reduce((acc, t) => acc + t.target_minutes, 0)} min)
          </h2>
        </div>

        <ol className="space-y-4">
          {brief.topics.map((topic, index) => {
            const cat = CATEGORY_META[topic.category] ?? {
              label: topic.category,
              color: "default" as const,
            };
            return (
              <li key={topic.id}>
                <Card>
                  <Card.Header className="flex-row flex-wrap items-start justify-between gap-3">
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="inline-flex size-6 items-center justify-center rounded-full bg-surface-secondary font-mono text-xs font-semibold text-foreground">
                          {index + 1}
                        </span>
                        <Card.Title>{topic.title}</Card.Title>
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <Chip color={cat.color} variant="soft" size="sm">
                        {cat.label}
                      </Chip>
                      <Chip color="default" variant="secondary" size="sm">
                        {topic.target_minutes} min
                      </Chip>
                    </div>
                  </Card.Header>

                  <Card.Content className="space-y-4">
                    <div className="rounded-xl bg-surface-secondary/60 p-3.5">
                      <p className="text-xs font-medium uppercase tracking-wider text-muted">
                        Opening Question Preview
                      </p>
                      <p className="mt-1.5 text-sm leading-relaxed text-foreground">
                        &ldquo;{topic.opening_question}&rdquo;
                      </p>
                    </div>

                    <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                      {topic.key_concepts_to_probe.length > 0 ? (
                        <div>
                          <p className="text-xs font-medium uppercase tracking-wider text-muted">
                            Key Concepts to Probe
                          </p>
                          <ul className="mt-1.5 list-disc space-y-1 pl-4 text-xs leading-relaxed text-foreground/90">
                            {topic.key_concepts_to_probe.map((concept, idx) => (
                              <li key={idx}>{concept}</li>
                            ))}
                          </ul>
                        </div>
                      ) : null}

                      {topic.nudge_hints.length > 0 ? (
                        <div>
                          <p className="text-xs font-medium uppercase tracking-wider text-muted">
                            Interviewer Nudge Hints
                          </p>
                          <ul className="mt-1.5 list-disc space-y-1 pl-4 text-xs leading-relaxed text-muted">
                            {topic.nudge_hints.map((hint, idx) => (
                              <li key={idx}>{hint}</li>
                            ))}
                          </ul>
                        </div>
                      ) : null}
                    </div>
                  </Card.Content>
                </Card>
              </li>
            );
          })}
        </ol>
      </section>

      <Card variant="secondary">
        <Card.Content className="flex flex-col items-start justify-between gap-4 py-5 sm:flex-row sm:items-center">
          <div>
            <p className="text-sm font-semibold text-foreground">
              Ready for your live voice interview?
            </p>
            <p className="mt-0.5 text-xs text-muted">
              This InterviewBrief will be injected directly into the LiveKit +
              Sarvam voice agent room in Module 4.
            </p>
          </div>
          <Button variant="primary" isDisabled>
            Start Live Voice Interview &mdash; Coming in Module 4
          </Button>
        </Card.Content>
      </Card>
    </div>
  );
}

export function InterviewPlanClient({ interviewId }: { interviewId: string }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [actionError, setActionError] = useState<string | null>(null);

  const query = usePollingResource({
    queryKey: intakeQueryKeys.interview(interviewId),
    queryFn: (signal) => getInterview(interviewId, signal),
    enabled: Boolean(interviewId),
    onTerminal: () => {
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.interviews(),
      });
    },
  });

  const interview = query.data;

  const retryMutation = useMutation({
    mutationFn: () => {
      if (!interview?.resume_id || !interview?.job_description_id) {
        throw new Error(
          "The linked resume or job description is no longer available.",
        );
      }
      return createInterview({
        resume_id: interview.resume_id,
        job_description_id: interview.job_description_id,
        target_duration_min: interview.target_duration_min,
      });
    },
    onSuccess: (created) => {
      setActionError(null);
      queryClient.setQueryData(intakeQueryKeys.interview(created.id), created);
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.interviews(),
      });
      router.push(`/interviews/${created.id}`);
    },
    onError: (err) => {
      setActionError(getApiErrorMessage(err));
    },
  });

  const deleteMutation = useMutation({
    mutationFn: () => deleteInterview(interviewId),
    onSuccess: () => {
      queryClient.removeQueries({
        queryKey: intakeQueryKeys.interview(interviewId),
      });
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.interviews(),
      });
      router.push("/dashboard");
    },
    onError: (err) => {
      setActionError(getApiErrorMessage(err));
    },
  });

  if (query.isPending && !interview) {
    return (
      <div className="space-y-4" role="status" aria-busy="true">
        <Skeleton className="h-10 w-2/3 rounded-lg" />
        <Skeleton className="h-32 w-full rounded-xl" />
        <Skeleton className="h-44 w-full rounded-xl" />
      </div>
    );
  }

  if ((query.isError && !interview) || !interview) {
    return (
      <div className="space-y-4">
        <Alert status="danger" role="alert">
          <Alert.Indicator />
          <Alert.Content>
            <Alert.Title>Could not load interview plan</Alert.Title>
            <Alert.Description>
              {getApiErrorMessage(query.error)}
            </Alert.Description>
          </Alert.Content>
        </Alert>
        <Link
          href="/dashboard"
          className="inline-block text-sm font-medium text-muted underline-offset-4 hover:text-foreground hover:underline"
        >
          &larr; Back to Dashboard
        </Link>
      </div>
    );
  }

  const canRetry =
    interview.status === "failed" &&
    Boolean(interview.resume_id && interview.job_description_id);

  return (
    <div className="space-y-6">
      <section className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="text-xs font-medium uppercase tracking-widest text-muted">
            Interview Plan Preview
          </p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-foreground sm:text-3xl">
            {interview.role_title}
          </h1>
          <p className="mt-1 text-sm text-muted">
            {[
              interview.company_name,
              `${interview.target_duration_min} min mock interview`,
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <StatusChip status={interview.status} size="md" />
          <ConfirmDeleteButton
            itemName={interview.role_title}
            itemKind="interview plan"
            isPending={deleteMutation.isPending}
            isDisabled={deleteMutation.isPending}
            onConfirm={() => deleteMutation.mutate()}
          />
        </div>
      </section>

      <Separator />

      {query.isError ? (
        <Alert status="warning" role="status">
          <Alert.Indicator />
          <Alert.Content>
            <Alert.Title>Background refresh failed</Alert.Title>
            <Alert.Description>
              Showing your previously loaded plan.{" "}
              {getApiErrorMessage(query.error)}
            </Alert.Description>
          </Alert.Content>
        </Alert>
      ) : null}

      {actionError ? (
        <Alert status="danger" role="alert">
          <Alert.Indicator />
          <Alert.Content>
            <Alert.Title>Action failed</Alert.Title>
            <Alert.Description>{actionError}</Alert.Description>
          </Alert.Content>
        </Alert>
      ) : null}

      {isInProgressStatus(interview.status) ? (
        <Card>
          <Card.Content className="space-y-4 py-8 text-center">
            <div className="mx-auto flex size-12 items-center justify-center rounded-full bg-accent/10 text-accent">
              <Spinner size="md" color="current" />
            </div>
            <div className="space-y-1">
              <h2 className="text-lg font-semibold text-foreground">
                {query.pollingTimedOut
                  ? "Plan generation is taking longer than expected"
                  : interview.status === "queued"
                    ? "Queued for interview plan generation..."
                    : "Crafting your personalized InterviewBrief..."}
              </h2>
              <p className="mx-auto max-w-md text-sm text-muted">
                {query.pollingTimedOut
                  ? "Auto-refresh paused after 3 minutes. Click below to check if your plan is ready."
                  : "Sarvam 105B is cross-referencing your resume projects with the job requirements to build targeted technical topics and opening questions."}
              </p>
            </div>
            {query.pollingTimedOut ? (
              <div>
                <Button
                  size="sm"
                  variant="secondary"
                  onPress={() => void query.refetch()}
                >
                  Check status now
                </Button>
              </div>
            ) : null}
          </Card.Content>
        </Card>
      ) : interview.status === "failed" ? (
        <Card>
          <Card.Content className="space-y-4 py-6">
            <Alert status="danger" role="alert">
              <Alert.Indicator />
              <Alert.Content>
                <Alert.Title>Interview plan generation failed</Alert.Title>
                <Alert.Description>
                  {interview.error_message ??
                    "We couldn't generate an interview plan right now. Please try again."}
                </Alert.Description>
              </Alert.Content>
            </Alert>
            <div className="flex flex-wrap items-center gap-3">
              {canRetry ? (
                <Button
                  variant="primary"
                  size="sm"
                  isPending={retryMutation.isPending}
                  onPress={() => {
                    setActionError(null);
                    retryMutation.mutate();
                  }}
                >
                  {({ isPending }) => (
                    <>
                      {isPending ? <Spinner color="current" size="sm" /> : null}
                      {isPending ? "Retrying..." : "Retry Plan Generation"}
                    </>
                  )}
                </Button>
              ) : null}
              <Link
                href="/interviews/new"
                className="text-sm font-medium text-muted underline-offset-4 hover:text-foreground hover:underline"
              >
                Choose a different Resume or Job Description &rarr;
              </Link>
            </div>
          </Card.Content>
        </Card>
      ) : interview.interview_plan_json ? (
        <InterviewBriefView brief={interview.interview_plan_json} />
      ) : null}
    </div>
  );
}
