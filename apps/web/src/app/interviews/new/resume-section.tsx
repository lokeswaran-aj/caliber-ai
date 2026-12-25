"use client";

import { IntakeSectionShell } from "@/components/intake/intake-section-shell";
import { PdfUploadDropzone } from "@/components/intake/pdf-upload-dropzone";
import { usePollingResource } from "@/hooks/use-polling-resource";
import { getApiErrorMessage } from "@/lib/api-client";
import {
  deleteResume,
  type ExtractedResume,
  formatFileSize,
  getListPollInterval,
  getResume,
  intakeQueryKeys,
  listResumes,
  resolveEffectiveSelectionId,
  type ResumeSummary,
  uploadResume,
} from "@/lib/intake-api";
import { Chip } from "@heroui/react";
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

function getResumeMeta(resume: ResumeSummary): string {
  return (
    [
      resume.original_filename,
      resume.file_size_bytes ? formatFileSize(resume.file_size_bytes) : null,
      resume.headline,
    ]
      .filter(Boolean)
      .join(" · ") || resume.source_type
  );
}

function ExtractedResumePreview({ resume }: { resume: ExtractedResume }) {
  const { basics, experience, projects, skills, education, achievements } =
    resume;

  return (
    <div className="space-y-4 rounded-xl border border-separator bg-surface-secondary/50 p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="text-base font-semibold text-foreground">
            {basics.full_name ?? "Candidate Resume"}
          </p>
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
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const resumesListQuery = useQuery({
    queryKey: intakeQueryKeys.resumes(),
    queryFn: ({ signal }) => listResumes(signal),
    refetchInterval: getListPollInterval,
  });

  const resumes = resumesListQuery.data ?? [];
  const effectiveSelectedId = resolveEffectiveSelectionId(
    selectedResumeId,
    resumes,
  );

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
      setUploadError(null);
      setDeleteError(null);
      queryClient.setQueryData(intakeQueryKeys.resume(created.id), created);
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.resumes(),
      });
      onSelectResume(created.id);
    },
    onError: (err) => {
      setUploadError(getApiErrorMessage(err));
    },
  });

  const deleteMutation = useMutation({
    mutationFn: async (resumeId: string) => {
      setDeletingId(resumeId);
      setDeleteError(null);
      await deleteResume(resumeId);
      return resumeId;
    },
    onSuccess: (deletedId) => {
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
      setDeleteError(getApiErrorMessage(err));
    },
  });

  return (
    <IntakeSectionShell
      title={<>Step 1 &mdash; Candidate Resume</>}
      description="Upload a PDF resume for automatic structured extraction via Sarvam Document AI"
      inputSlot={
        <PdfUploadDropzone
          label="Drop your resume PDF here or click to browse"
          description="We extract your roles, projects, education, and skills into a structured profile."
          consentLabel="I consent to Caliber AI storing my resume PDF and processing it with Sarvam AI to extract structured career details for my mock interview. I can delete it at any time."
          uploadButtonLabel="Upload & Extract Resume"
          isUploading={uploadMutation.isPending}
          errorMessage={uploadError}
          onUpload={async (file) => {
            setUploadError(null);
            await uploadMutation.mutateAsync(file);
          }}
        />
      }
      listHeading="Your Resumes"
      emptyMessage="No resumes uploaded yet. Upload a PDF above or use a Demo Preset to get started."
      itemKind="resume"
      items={resumes}
      isListPending={resumesListQuery.isPending}
      isListFetching={resumesListQuery.isFetching}
      isListError={resumesListQuery.isError}
      listError={resumesListQuery.error}
      selectedId={effectiveSelectedId}
      onSelect={onSelectResume}
      getItemLabel={getResumeLabel}
      getItemMeta={getResumeMeta}
      deletingId={deletingId}
      isDeletePending={deleteMutation.isPending}
      deleteError={deleteError}
      onDelete={(id) => deleteMutation.mutate(id)}
      previewHeading="Selected Resume Preview"
      detail={detailQuery}
      queuedTitle="Resume queued for extraction"
      processingTitle="Extracting structured resume data..."
      processingDescription="Sarvam Document AI is reading your PDF. This usually takes 5–15 seconds and updates automatically."
      failedTitle="Resume extraction failed"
      failedFallback="We could not extract this PDF. Please upload a readable text-based PDF resume."
      renderReadyPreview={(detail) =>
        detail.extracted_json ? (
          <ExtractedResumePreview resume={detail.extracted_json} />
        ) : null
      }
    />
  );
}
