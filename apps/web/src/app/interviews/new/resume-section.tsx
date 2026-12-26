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
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

export interface ResumeSectionProps {
  selectedResumeId: string | null;
  onSelectResume: (resumeId: string | null) => void;
  hideHeading?: boolean;
}

function getResumeLabel(resume: ResumeSummary): string {
  if (resume.candidate_name) {
    return resume.candidate_name;
  }
  if (resume.original_filename) {
    return resume.original_filename;
  }
  if (resume.demo_preset_id) {
    return "Sample resume";
  }
  return "Uploaded resume";
}

function getResumeMeta(resume: ResumeSummary): string {
  return (
    [
      resume.original_filename,
      resume.file_size_bytes ? formatFileSize(resume.file_size_bytes) : null,
      resume.headline,
    ]
      .filter(Boolean)
      .join(", ") || resume.source_type
  );
}

function ExtractedResumePreview({ resume }: { resume: ExtractedResume }) {
  const { basics, experience, projects, skills, education, achievements } =
    resume;
  const flatSkills = Array.from(
    new Set(skills.flatMap((group) => group.items)),
  );
  return (
    <div className="space-y-6">
      <div>
        <p className="font-medium">{basics.full_name ?? "Name not found"}</p>
        {basics.headline || basics.location ? (
          <p className="text-muted">
            {[basics.headline, basics.location].filter(Boolean).join(", ")}
          </p>
        ) : null}
        {basics.summary ? (
          <p className="mt-2 max-w-[62ch] text-pretty">{basics.summary}</p>
        ) : null}
      </div>

      {flatSkills.length > 0 ? (
        <div>
          <h4 className="font-medium">Skills</h4>
          <p className="mt-1 max-w-[62ch] text-pretty text-muted">
            {flatSkills.slice(0, 18).join(", ")}
            {flatSkills.length > 18 ? ` and ${flatSkills.length - 18} more` : ""}
          </p>
        </div>
      ) : null}

      {experience.length > 0 ? (
        <div>
          <h4 className="font-medium">Recent experience</h4>
          <ul className="mt-2 space-y-4">
            {experience.slice(0, 3).map((exp, idx) => (
              <li key={`${exp.company ?? "exp"}-${idx}`}>
                <div className="flex flex-wrap items-baseline justify-between gap-x-4">
                  <span>
                    {[exp.role, exp.company].filter(Boolean).join(", ") ||
                      "Role not found"}
                  </span>
                  {exp.start_date || exp.end_date ? (
                    <span className="text-sm tabular-nums text-muted">
                      {[exp.start_date, exp.end_date]
                        .filter(Boolean)
                        .join(" to ")}
                    </span>
                  ) : null}
                </div>
                {exp.highlights.length > 0 ? (
                  <ul className="mt-1 max-w-[62ch] list-disc space-y-1 pl-5 text-sm text-muted">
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
        <div>
          <h4 className="font-medium">Projects</h4>
          <ul className="mt-2 space-y-4">
            {projects.slice(0, 3).map((proj, idx) => (
              <li key={`${proj.name ?? "proj"}-${idx}`}>
                <p>{proj.name ?? "Unnamed project"}</p>
                {proj.technologies.length > 0 ? (
                  <p className="text-sm text-muted">
                    {proj.technologies.join(", ")}
                  </p>
                ) : null}
                {proj.highlights[0] ? (
                  <p className="mt-1 max-w-[62ch] text-sm text-muted">
                    {proj.highlights[0]}
                  </p>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {education.length > 0 ? (
        <div>
          <h4 className="font-medium">Education</h4>
          <ul className="mt-1 space-y-1 text-muted">
            {education.slice(0, 2).map((edu, idx) => (
              <li key={idx}>
                {[edu.degree, edu.institution].filter(Boolean).join(", ")}
                {edu.end_date ? ` (${edu.end_date})` : ""}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {achievements.length > 0 ? (
        <div>
          <h4 className="font-medium">Achievements</h4>
          <ul className="mt-1 max-w-[62ch] list-disc space-y-1 pl-5 text-muted">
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
  hideHeading = false,
}: ResumeSectionProps) {
  const queryClient = useQueryClient();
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
      setDeleteError(null);
      await deleteResume(resumeId);
      return resumeId;
    },
    onSuccess: (deletedId) => {
      const latestResumes =
        queryClient.getQueryData<ResumeSummary[]>(intakeQueryKeys.resumes()) ??
        resumes;
      queryClient.removeQueries({
        queryKey: intakeQueryKeys.resume(deletedId),
      });
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.resumes(),
      });
      if (effectiveSelectedId === deletedId) {
        const nextResume = latestResumes.find((item) => item.id !== deletedId);
        onSelectResume(nextResume?.id ?? null);
      }
    },
    onError: (err) => {
      setDeleteError(getApiErrorMessage(err));
    },
  });

  const deletingId = deleteMutation.isPending
    ? (deleteMutation.variables ?? null)
    : null;

  return (
    <IntakeSectionShell
      title={hideHeading ? undefined : "Resume"}
      description={
        hideHeading
          ? undefined
          : "Upload your resume PDF or choose a saved one."
      }
      inputSlot={
        <PdfUploadDropzone
          label="Upload resume PDF"
          description="Drop a PDF here or choose a file to upload immediately."
          isUploading={uploadMutation.isPending}
          errorMessage={uploadError}
          onUpload={async (file) => {
            setUploadError(null);
            await uploadMutation.mutateAsync(file);
          }}
        />
      }
      savedLabel="Saved resumes"
      itemKind="resume"
      items={resumes}
      isListPending={resumesListQuery.isPending}
      isListError={resumesListQuery.isError}
      listError={resumesListQuery.error}
      onRetryList={() => void resumesListQuery.refetch()}
      selectedId={effectiveSelectedId}
      onSelect={onSelectResume}
      getItemLabel={getResumeLabel}
      getItemMeta={getResumeMeta}
      deletingId={deletingId}
      isDeletePending={deleteMutation.isPending}
      deleteError={deleteError}
      onDelete={(id) => deleteMutation.mutate(id)}
      previewHeading="View extracted resume details"
      detail={detailQuery}
      queuedTitle="Your resume is next in line"
      processingTitle="Reading your resume…"
      processingDescription="This usually takes 5 to 15 seconds. The page updates by itself."
      failedTitle="Could not read this resume"
      failedFallback="Upload a PDF with selectable text and try again."
      renderReadyPreview={(detail) =>
        detail.extracted_json ? (
          <ExtractedResumePreview resume={detail.extracted_json} />
        ) : null
      }
    />
  );
}
