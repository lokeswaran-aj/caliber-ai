"use client";

import { PdfUploadDropzone } from "@/components/intake/pdf-upload-dropzone";
import { StatusChip } from "@/components/intake/status-chip";
import { usePollingResource } from "@/hooks/use-polling-resource";
import { getApiErrorMessage } from "@/lib/api-client";
import {
  deleteResume,
  type ExtractedResume,
  formatFileSize,
  getResume,
  intakeQueryKeys,
  isInProgressStatus,
  listResumes,
  type ResumeSummary,
  uploadResume,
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
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

export interface ResumeSectionProps {
  selectedResumeId: string | null;
  onSelectResume: (resumeId: string | null) => void;
}

function getResumeLabel(resume: ResumeSummary): string {
  if (resume.candidate_name) {
    return resume.candidate_name;
  }
  if (resume.original_filename) {
    return resume.original_filename;
  }
  if (resume.demo_preset_id) {
    return `Demo Resume (${resume.demo_preset_id})`;
  }
  return "Uploaded Resume";
}

function ExtractedResumePreview({ resume }: { resume: ExtractedResume }) {
  const { basics, experience, projects, skills, education, achievements } =
    resume;

  return (
    <div className="space-y-4 rounded-xl border border-separator bg-surface-secondary/50 p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h4 className="text-base font-semibold text-foreground">
            {basics.full_name ?? "Candidate Resume"}
          </h4>
          {basics.headline || basics.location ? (
            <p className="mt-0.5 text-xs text-muted">
              {[basics.headline, basics.location].filter(Boolean).join(" · ")}
            </p>
          ) : null}
        </div>
        <Chip color="success" variant="soft" size="sm">
          Extracted
        </Chip>
      </div>

      {basics.summary ? (
        <p className="text-sm leading-relaxed text-foreground/90">
          {basics.summary}
        </p>
      ) : null}

      {skills.length > 0 ? (
        <div className="space-y-2">
          <p className="text-xs font-medium uppercase tracking-wider text-muted">
            Skills
          </p>
          <div className="flex flex-wrap gap-1.5">
            {skills
              .flatMap((group) => group.items)
              .slice(0, 18)
              .map((skill, idx) => (
                <Chip
                  key={`${skill}-${idx}`}
                  color="default"
                  variant="secondary"
                  size="sm"
                >
                  {skill}
                </Chip>
              ))}
          </div>
        </div>
      ) : null}

      {experience.length > 0 ? (
        <div className="space-y-2">
          <p className="text-xs font-medium uppercase tracking-wider text-muted">
            Recent Experience ({experience.length})
          </p>
          <ul className="space-y-2.5">
            {experience.slice(0, 3).map((exp, idx) => (
              <li
                key={`${exp.company ?? "exp"}-${idx}`}
                className="rounded-lg bg-surface p-3 text-sm"
              >
                <div className="flex flex-wrap items-baseline justify-between gap-1">
                  <span className="font-medium text-foreground">
                    {[exp.role, exp.company].filter(Boolean).join(" — ") ||
                      "Experience"}
                  </span>
                  {exp.start_date || exp.end_date ? (
                    <span className="text-xs text-muted">
                      {[exp.start_date, exp.end_date]
                        .filter(Boolean)
                        .join(" – ")}
                    </span>
                  ) : null}
                </div>
                {exp.highlights.length > 0 ? (
                  <ul className="mt-1.5 list-disc space-y-1 pl-4 text-xs leading-relaxed text-muted">
                    {exp.highlights.slice(0, 2).map((item, hIdx) => (
                      <li key={hIdx}>{item}</li>
                    ))}
                  </ul>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {projects.length > 0 ? (
        <div className="space-y-2">
          <p className="text-xs font-medium uppercase tracking-wider text-muted">
            Key Projects ({projects.length})
          </p>
          <ul className="space-y-2">
            {projects.slice(0, 3).map((proj, idx) => (
              <li
                key={`${proj.name ?? "proj"}-${idx}`}
                className="rounded-lg bg-surface p-3 text-xs"
              >
                <p className="font-medium text-foreground">
                  {proj.name ?? "Project"}
                </p>
                {proj.technologies.length > 0 ? (
                  <p className="mt-0.5 text-muted">
                    {proj.technologies.join(", ")}
                  </p>
                ) : null}
                {proj.highlights[0] ? (
                  <p className="mt-1 leading-relaxed text-muted">
                    {proj.highlights[0]}
                  </p>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {education.length > 0 ? (
        <div className="space-y-1">
          <p className="text-xs font-medium uppercase tracking-wider text-muted">
            Education
          </p>
          <ul className="space-y-1 text-xs text-foreground/90">
            {education.slice(0, 2).map((edu, idx) => (
              <li key={idx}>
                {[edu.degree, edu.institution].filter(Boolean).join(" — ")}
                {edu.end_date ? ` (${edu.end_date})` : ""}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {achievements.length > 0 ? (
        <div className="space-y-1">
          <p className="text-xs font-medium uppercase tracking-wider text-muted">
            Achievements
          </p>
          <ul className="list-disc space-y-0.5 pl-4 text-xs text-muted">
            {achievements.slice(0, 3).map((ach, idx) => (
              <li key={idx}>{ach}</li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

export function ResumeSection({
  selectedResumeId,
  onSelectResume,
}: ResumeSectionProps) {
  const queryClient = useQueryClient();
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const resumesListQuery = useQuery({
    queryKey: intakeQueryKeys.resumes(),
    queryFn: ({ signal }) => listResumes(signal),
  });

  const resumes = resumesListQuery.data ?? [];
  const effectiveSelectedId =
    selectedResumeId && resumes.some((r) => r.id === selectedResumeId)
      ? selectedResumeId
      : (selectedResumeId ?? resumes[0]?.id ?? null);

  const detailQuery = usePollingResource({
    queryKey: effectiveSelectedId
      ? intakeQueryKeys.resume(effectiveSelectedId)
      : ["resumes", "none"],
    queryFn: (signal) => getResume(effectiveSelectedId!, signal),
    enabled: Boolean(effectiveSelectedId),
    onTerminal: () => {
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.resumes(),
      });
    },
  });

  const uploadMutation = useMutation({
    mutationFn: (file: File) => uploadResume(file),
    onSuccess: (created) => {
      setActionError(null);
      queryClient.setQueryData(intakeQueryKeys.resume(created.id), created);
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.resumes(),
      });
      onSelectResume(created.id);
    },
    onError: (err) => {
      setActionError(getApiErrorMessage(err));
    },
  });

  const deleteMutation = useMutation({
    mutationFn: async (resumeId: string) => {
      setDeletingId(resumeId);
      await deleteResume(resumeId);
      return resumeId;
    },
    onSuccess: (deletedId) => {
      setActionError(null);
      setDeletingId(null);
      queryClient.removeQueries({
        queryKey: intakeQueryKeys.resume(deletedId),
      });
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.resumes(),
      });
      if (effectiveSelectedId === deletedId) {
        const nextResume = resumes.find((item) => item.id !== deletedId);
        onSelectResume(nextResume?.id ?? null);
      }
    },
    onError: (err) => {
      setDeletingId(null);
      setActionError(getApiErrorMessage(err));
    },
  });

  const activeResume = detailQuery.data;

  return (
    <Card>
      <Card.Header className="flex-row items-start justify-between gap-3">
        <div>
          <Card.Title>Step 1 &mdash; Candidate Resume</Card.Title>
          <Card.Description>
            Upload a PDF resume for automatic structured extraction via Sarvam
            Document AI
          </Card.Description>
        </div>
        {activeResume ? <StatusChip status={activeResume.status} /> : null}
      </Card.Header>

      <Card.Content className="space-y-6">
        <PdfUploadDropzone
          label="Drop your resume PDF here or click to browse"
          description="We extract your roles, projects, education, and skills into a structured profile."
          consentLabel="I consent to Caliber AI storing my resume PDF and processing it with Sarvam AI to extract structured career details for my mock interview. I can delete it at any time."
          uploadButtonLabel="Upload & Extract Resume"
          isUploading={uploadMutation.isPending}
          errorMessage={actionError}
          onUpload={async (file) => {
            setActionError(null);
            await uploadMutation.mutateAsync(file);
          }}
        />

        <Separator />

        <div className="space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-xs font-medium uppercase tracking-wider text-muted">
              Your Resumes ({resumes.length})
            </h3>
            {resumesListQuery.isFetching && !resumesListQuery.isPending ? (
              <span className="text-xs text-muted">Refreshing...</span>
            ) : null}
          </div>

          {resumesListQuery.isPending ? (
            <div className="space-y-2" role="status" aria-busy="true">
              <Skeleton className="h-12 w-full rounded-lg" />
              <Skeleton className="h-12 w-full rounded-lg" />
            </div>
          ) : resumesListQuery.isError ? (
            <Alert status="danger" role="alert">
              <Alert.Indicator />
              <Alert.Content>
                <Alert.Title>Could not load resumes</Alert.Title>
                <Alert.Description>
                  {getApiErrorMessage(resumesListQuery.error)}
                </Alert.Description>
              </Alert.Content>
            </Alert>
          ) : resumes.length === 0 ? (
            <p className="rounded-lg border border-dashed border-separator px-4 py-5 text-center text-sm text-muted">
              No resumes uploaded yet. Upload a PDF above to get started.
            </p>
          ) : (
            <ul className="space-y-2">
              {resumes.map((resume) => {
                const isSelected = resume.id === effectiveSelectedId;
                const isDeletingThis = deletingId === resume.id;
                return (
                  <li
                    key={resume.id}
                    className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border p-3 transition-colors ${
                      isSelected
                        ? "border-accent bg-accent/5"
                        : "border-separator bg-surface hover:bg-surface-secondary/50"
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => onSelectResume(resume.id)}
                      className="flex min-w-0 flex-1 flex-col text-left focus-visible:outline-none"
                    >
                      <span className="truncate text-sm font-medium text-foreground">
                        {getResumeLabel(resume)}
                      </span>
                      <span className="mt-0.5 truncate text-xs text-muted">
                        {[
                          resume.original_filename,
                          resume.file_size_bytes
                            ? formatFileSize(resume.file_size_bytes)
                            : null,
                          resume.headline,
                        ]
                          .filter(Boolean)
                          .join(" · ") || resume.source_type}
                      </span>
                    </button>

                    <div className="flex items-center gap-2">
                      <StatusChip status={resume.status} size="sm" />
                      <Button
                        size="sm"
                        variant="ghost"
                        isPending={isDeletingThis}
                        isDisabled={deleteMutation.isPending}
                        onPress={() => deleteMutation.mutate(resume.id)}
                      >
                        {({ isPending }) =>
                          isPending ? <Spinner size="sm" /> : "Delete"
                        }
                      </Button>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        {effectiveSelectedId ? (
          <div className="space-y-3">
            <h3 className="text-xs font-medium uppercase tracking-wider text-muted">
              Selected Resume Preview
            </h3>

            {detailQuery.isPending ? (
              <div className="space-y-2" role="status" aria-busy="true">
                <Skeleton className="h-24 w-full rounded-xl" />
              </div>
            ) : detailQuery.isError ? (
              <Alert status="danger" role="alert">
                <Alert.Indicator />
                <Alert.Content>
                  <Alert.Title>Could not load resume details</Alert.Title>
                  <Alert.Description>
                    {getApiErrorMessage(detailQuery.error)}
                  </Alert.Description>
                </Alert.Content>
              </Alert>
            ) : activeResume ? (
              isInProgressStatus(activeResume.status) ? (
                <Alert status="accent" role="status">
                  <Alert.Indicator />
                  <Alert.Content>
                    <Alert.Title>
                      {detailQuery.pollingTimedOut
                        ? "Extraction is taking longer than expected"
                        : activeResume.status === "queued"
                          ? "Resume queued for extraction"
                          : "Extracting structured resume data..."}
                    </Alert.Title>
                    <Alert.Description>
                      {detailQuery.pollingTimedOut
                        ? "Auto-refresh paused after 3 minutes. Click refresh below to check status again."
                        : "Sarvam Document AI is reading your PDF. This usually takes 5–15 seconds and updates automatically."}
                    </Alert.Description>
                    {detailQuery.pollingTimedOut ? (
                      <div className="mt-2">
                        <Button
                          size="sm"
                          variant="secondary"
                          onPress={() => void detailQuery.refetch()}
                        >
                          Check status now
                        </Button>
                      </div>
                    ) : null}
                  </Alert.Content>
                </Alert>
              ) : activeResume.status === "failed" ? (
                <Alert status="danger" role="alert">
                  <Alert.Indicator />
                  <Alert.Content>
                    <Alert.Title>Resume extraction failed</Alert.Title>
                    <Alert.Description>
                      {activeResume.error_message ??
                        "We could not extract this PDF. Please upload a readable text-based PDF resume."}
                    </Alert.Description>
                  </Alert.Content>
                </Alert>
              ) : activeResume.extracted_json ? (
                <ExtractedResumePreview resume={activeResume.extracted_json} />
              ) : null
            ) : null}
          </div>
        ) : null}
      </Card.Content>
    </Card>
  );
}
