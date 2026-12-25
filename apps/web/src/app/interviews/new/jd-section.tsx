"use client";

import { PdfUploadDropzone } from "@/components/intake/pdf-upload-dropzone";
import { StatusChip } from "@/components/intake/status-chip";
import { usePollingResource } from "@/hooks/use-polling-resource";
import { getApiErrorMessage } from "@/lib/api-client";
import {
  createJobDescriptionFromText,
  createJobDescriptionFromUrl,
  deleteJobDescription,
  type ExtractedJobDescription,
  formatFileSize,
  getJobDescription,
  intakeQueryKeys,
  isInProgressStatus,
  type JobDescriptionDetail,
  type JobDescriptionSummary,
  listJobDescriptions,
  MAX_JD_TEXT_CHARS,
  MIN_JD_TEXT_CHARS,
  uploadJobDescriptionPdf,
  validateClientJdUrl,
} from "@/lib/intake-api";
import {
  Alert,
  Button,
  Card,
  Chip,
  FieldError,
  Form,
  Input,
  Label,
  Separator,
  Skeleton,
  Spinner,
  Tabs,
  TextArea,
  TextField,
} from "@heroui/react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Controller, useForm, useWatch } from "react-hook-form";
import { z } from "zod";

export interface JdSectionProps {
  selectedJdId: string | null;
  onSelectJd: (jdId: string | null) => void;
}

const jdUrlSchema = z.object({
  sourceUrl: z
    .string()
    .trim()
    .superRefine((val, ctx) => {
      const error = validateClientJdUrl(val);
      if (error) {
        ctx.addIssue({
          code: "custom",
          message: error,
        });
      }
    }),
});

type JdUrlValues = z.infer<typeof jdUrlSchema>;

const jdTextSchema = z.object({
  rawText: z
    .string()
    .trim()
    .min(
      MIN_JD_TEXT_CHARS,
      `Job description text must be at least ${MIN_JD_TEXT_CHARS} characters.`,
    )
    .max(
      MAX_JD_TEXT_CHARS,
      `Job description text must be ${MAX_JD_TEXT_CHARS.toLocaleString()} characters or fewer.`,
    ),
});

type JdTextValues = z.infer<typeof jdTextSchema>;

function getJdLabel(jd: JobDescriptionSummary): string {
  if (jd.role_title && jd.company_name) {
    return `${jd.role_title} — ${jd.company_name}`;
  }
  if (jd.role_title) {
    return jd.role_title;
  }
  if (jd.original_filename) {
    return jd.original_filename;
  }
  if (jd.source_url) {
    try {
      const parsed = new URL(jd.source_url);
      return `${parsed.hostname}${parsed.pathname}`.slice(0, 64);
    } catch {
      return jd.source_url.slice(0, 64);
    }
  }
  if (jd.demo_preset_id) {
    return `Demo JD (${jd.demo_preset_id})`;
  }
  return "Pasted Job Description";
}

function getSourceBadge(sourceType: string): string {
  if (sourceType === "url") return "URL";
  if (sourceType === "pdf") return "PDF";
  if (sourceType === "text") return "Text";
  if (sourceType === "demo") return "Demo";
  return sourceType;
}

function ExtractedJdPreview({ jd }: { jd: ExtractedJobDescription }) {
  const combinedSkills = Array.from(
    new Set([...jd.required_skills, ...jd.tech_stack]),
  );

  return (
    <div className="space-y-4 rounded-xl border border-separator bg-surface-secondary/50 p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h4 className="text-base font-semibold text-foreground">
            {jd.role_title ?? "Target Role"}
          </h4>
          {jd.company_name || jd.location || jd.experience_level ? (
            <p className="mt-0.5 text-xs text-muted">
              {[jd.company_name, jd.location, jd.experience_level]
                .filter(Boolean)
                .join(" · ")}
            </p>
          ) : null}
        </div>
        <Chip color="success" variant="soft" size="sm">
          Extracted
        </Chip>
      </div>

      {jd.role_summary ? (
        <p className="text-sm leading-relaxed text-foreground/90">
          {jd.role_summary}
        </p>
      ) : null}

      {combinedSkills.length > 0 ? (
        <div className="space-y-2">
          <p className="text-xs font-medium uppercase tracking-wider text-muted">
            Required Skills &amp; Tech Stack
          </p>
          <div className="flex flex-wrap gap-1.5">
            {combinedSkills.slice(0, 18).map((skill, idx) => (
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

      {jd.responsibilities.length > 0 ? (
        <div className="space-y-1.5">
          <p className="text-xs font-medium uppercase tracking-wider text-muted">
            Key Responsibilities ({jd.responsibilities.length})
          </p>
          <ul className="list-disc space-y-1 pl-4 text-xs leading-relaxed text-muted">
            {jd.responsibilities.slice(0, 4).map((resp, idx) => (
              <li key={idx}>{resp}</li>
            ))}
          </ul>
        </div>
      ) : null}

      {jd.interview_focus_areas.length > 0 ? (
        <div className="space-y-1.5">
          <p className="text-xs font-medium uppercase tracking-wider text-muted">
            Likely Interview Focus Areas
          </p>
          <div className="flex flex-wrap gap-1.5">
            {jd.interview_focus_areas.slice(0, 6).map((area, idx) => (
              <Chip
                key={`${area}-${idx}`}
                color="accent"
                variant="soft"
                size="sm"
              >
                {area}
              </Chip>
            ))}
          </div>
        </div>
      ) : null}
    </div>
  );
}

export function JdSection({ selectedJdId, onSelectJd }: JdSectionProps) {
  const queryClient = useQueryClient();
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const jdsListQuery = useQuery({
    queryKey: intakeQueryKeys.jobDescriptions(),
    queryFn: ({ signal }) => listJobDescriptions(signal),
  });

  const jds = jdsListQuery.data ?? [];
  const effectiveSelectedId =
    selectedJdId && jds.some((j) => j.id === selectedJdId)
      ? selectedJdId
      : (selectedJdId ?? jds[0]?.id ?? null);

  const detailQuery = usePollingResource({
    queryKey: effectiveSelectedId
      ? intakeQueryKeys.jobDescription(effectiveSelectedId)
      : ["job-descriptions", "none"],
    queryFn: (signal) => getJobDescription(effectiveSelectedId!, signal),
    enabled: Boolean(effectiveSelectedId),
    onTerminal: () => {
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.jobDescriptions(),
      });
    },
  });

  const handleCreated = (created: JobDescriptionDetail) => {
    setActionError(null);
    queryClient.setQueryData(
      intakeQueryKeys.jobDescription(created.id),
      created,
    );
    void queryClient.invalidateQueries({
      queryKey: intakeQueryKeys.jobDescriptions(),
    });
    onSelectJd(created.id);
  };

  const urlForm = useForm<JdUrlValues>({
    resolver: zodResolver(jdUrlSchema),
    mode: "onChange",
    defaultValues: { sourceUrl: "" },
  });

  const textForm = useForm<JdTextValues>({
    resolver: zodResolver(jdTextSchema),
    defaultValues: { rawText: "" },
  });

  const urlMutation = useMutation({
    mutationFn: (url: string) => createJobDescriptionFromUrl(url),
    onSuccess: (created) => {
      urlForm.reset();
      handleCreated(created);
    },
    onError: (err) => {
      setActionError(getApiErrorMessage(err));
    },
  });

  const textMutation = useMutation({
    mutationFn: (rawText: string) => createJobDescriptionFromText(rawText),
    onSuccess: (created) => {
      textForm.reset();
      handleCreated(created);
    },
    onError: (err) => {
      setActionError(getApiErrorMessage(err));
    },
  });

  const pdfMutation = useMutation({
    mutationFn: (file: File) => uploadJobDescriptionPdf(file),
    onSuccess: (created) => {
      handleCreated(created);
    },
    onError: (err) => {
      setActionError(getApiErrorMessage(err));
    },
  });

  const deleteMutation = useMutation({
    mutationFn: async (jdId: string) => {
      setDeletingId(jdId);
      await deleteJobDescription(jdId);
      return jdId;
    },
    onSuccess: (deletedId) => {
      setActionError(null);
      setDeletingId(null);
      queryClient.removeQueries({
        queryKey: intakeQueryKeys.jobDescription(deletedId),
      });
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.jobDescriptions(),
      });
      if (effectiveSelectedId === deletedId) {
        const nextJd = jds.find((item) => item.id !== deletedId);
        onSelectJd(nextJd?.id ?? null);
      }
    },
    onError: (err) => {
      setDeletingId(null);
      setActionError(getApiErrorMessage(err));
    },
  });

  const activeJd = detailQuery.data;
  const rawTextValue =
    useWatch({ control: textForm.control, name: "rawText" }) ?? "";

  return (
    <Card>
      <Card.Header className="flex-row items-start justify-between gap-3">
        <div>
          <Card.Title>Step 2 &mdash; Target Job Description</Card.Title>
          <Card.Description>
            Paste a public job posting URL, upload a JD PDF, or paste the role
            description directly
          </Card.Description>
        </div>
        {activeJd ? <StatusChip status={activeJd.status} /> : null}
      </Card.Header>

      <Card.Content className="space-y-6">
        <Tabs className="w-full" defaultSelectedKey="url">
          <Tabs.ListContainer>
            <Tabs.List aria-label="Job description input methods">
              <Tabs.Tab id="url">
                Job URL
                <Tabs.Indicator />
              </Tabs.Tab>
              <Tabs.Tab id="pdf">
                Upload PDF
                <Tabs.Indicator />
              </Tabs.Tab>
              <Tabs.Tab id="text">
                Paste Text
                <Tabs.Indicator />
              </Tabs.Tab>
            </Tabs.List>
          </Tabs.ListContainer>

          <Tabs.Panel id="url" className="pt-4">
            <Form
              validationBehavior="aria"
              className="space-y-4"
              onSubmit={urlForm.handleSubmit((values) => {
                setActionError(null);
                urlMutation.mutate(values.sourceUrl);
              })}
            >
              <Controller
                control={urlForm.control}
                name="sourceUrl"
                render={({ field, fieldState }) => (
                  <TextField
                    isRequired
                    isInvalid={fieldState.invalid}
                    name={field.name}
                    type="url"
                    value={field.value}
                    variant="secondary"
                    onBlur={field.onBlur}
                    onChange={(val) => {
                      setActionError(null);
                      field.onChange(val);
                    }}
                  >
                    <Label>Job Posting URL</Label>
                    <Input
                      ref={field.ref}
                      placeholder="https://jobs.ashbyhq.com/... or Greenhouse / Lever / Workday / company careers"
                    />
                    {fieldState.error ? (
                      <FieldError>{fieldState.error.message}</FieldError>
                    ) : null}
                  </TextField>
                )}
              />
              <p className="text-xs text-muted">
                Works great with Ashby, Lever, Greenhouse, Workday, YC Jobs, and
                company career pages. LinkedIn links are blocked by LinkedIn —
                use <strong>Paste Text</strong> or <strong>Upload PDF</strong>{" "}
                for LinkedIn roles.
              </p>

              {actionError ? (
                <Alert status="danger" role="alert">
                  <Alert.Indicator />
                  <Alert.Content>
                    <Alert.Title>Could not extract job URL</Alert.Title>
                    <Alert.Description>{actionError}</Alert.Description>
                  </Alert.Content>
                </Alert>
              ) : null}

              <div className="flex justify-end">
                <Button
                  type="submit"
                  variant="primary"
                  size="sm"
                  isPending={urlMutation.isPending}
                >
                  {({ isPending }) => (
                    <>
                      {isPending ? <Spinner color="current" size="sm" /> : null}
                      {isPending
                        ? "Submitting URL..."
                        : "Fetch & Extract Job Description"}
                    </>
                  )}
                </Button>
              </div>
            </Form>
          </Tabs.Panel>

          <Tabs.Panel id="pdf" className="pt-4">
            <PdfUploadDropzone
              label="Drop a job description PDF here or click to browse"
              description="We extract role title, company context, required skills, and responsibilities via Sarvam Document AI."
              consentLabel="I consent to Caliber AI storing this job description PDF and processing it with Sarvam AI to tailor my mock interview. I can delete it at any time."
              uploadButtonLabel="Upload & Extract JD PDF"
              isUploading={pdfMutation.isPending}
              errorMessage={actionError}
              onUpload={async (file) => {
                setActionError(null);
                await pdfMutation.mutateAsync(file);
              }}
            />
          </Tabs.Panel>

          <Tabs.Panel id="text" className="pt-4">
            <Form
              validationBehavior="aria"
              className="space-y-4"
              onSubmit={textForm.handleSubmit((values) => {
                setActionError(null);
                textMutation.mutate(values.rawText);
              })}
            >
              <Controller
                control={textForm.control}
                name="rawText"
                render={({ field, fieldState }) => (
                  <TextField
                    isRequired
                    isInvalid={fieldState.invalid}
                    name={field.name}
                    value={field.value}
                    variant="secondary"
                    onBlur={field.onBlur}
                    onChange={(val) => {
                      setActionError(null);
                      field.onChange(val);
                    }}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <Label>Job Description Text</Label>
                      <span className="text-xs text-muted">
                        {rawTextValue.trim().length.toLocaleString()} /{" "}
                        {MAX_JD_TEXT_CHARS.toLocaleString()} chars
                      </span>
                    </div>
                    <TextArea
                      ref={field.ref}
                      rows={7}
                      fullWidth
                      placeholder="Paste the full job title, responsibilities, required skills, and tech stack..."
                    />
                    {fieldState.error ? (
                      <FieldError>{fieldState.error.message}</FieldError>
                    ) : null}
                  </TextField>
                )}
              />

              {actionError ? (
                <Alert status="danger" role="alert">
                  <Alert.Indicator />
                  <Alert.Content>
                    <Alert.Title>Could not submit job description</Alert.Title>
                    <Alert.Description>{actionError}</Alert.Description>
                  </Alert.Content>
                </Alert>
              ) : null}

              <div className="flex justify-end">
                <Button
                  type="submit"
                  variant="primary"
                  size="sm"
                  isPending={textMutation.isPending}
                >
                  {({ isPending }) => (
                    <>
                      {isPending ? <Spinner color="current" size="sm" /> : null}
                      {isPending
                        ? "Submitting text..."
                        : "Extract Job Description"}
                    </>
                  )}
                </Button>
              </div>
            </Form>
          </Tabs.Panel>
        </Tabs>

        <Separator />

        <div className="space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-xs font-medium uppercase tracking-wider text-muted">
              Your Job Descriptions ({jds.length})
            </h3>
            {jdsListQuery.isFetching && !jdsListQuery.isPending ? (
              <span className="text-xs text-muted">Refreshing...</span>
            ) : null}
          </div>

          {jdsListQuery.isPending ? (
            <div className="space-y-2" role="status" aria-busy="true">
              <Skeleton className="h-12 w-full rounded-lg" />
              <Skeleton className="h-12 w-full rounded-lg" />
            </div>
          ) : jdsListQuery.isError ? (
            <Alert status="danger" role="alert">
              <Alert.Indicator />
              <Alert.Content>
                <Alert.Title>Could not load job descriptions</Alert.Title>
                <Alert.Description>
                  {getApiErrorMessage(jdsListQuery.error)}
                </Alert.Description>
              </Alert.Content>
            </Alert>
          ) : jds.length === 0 ? (
            <p className="rounded-lg border border-dashed border-separator px-4 py-5 text-center text-sm text-muted">
              No job descriptions added yet. Paste a job URL, upload a PDF,
              paste text, or pick a Demo Preset above.
            </p>
          ) : (
            <ul className="space-y-2">
              {jds.map((jd) => {
                const isSelected = jd.id === effectiveSelectedId;
                const isDeletingThis = deletingId === jd.id;
                return (
                  <li
                    key={jd.id}
                    className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border p-3 transition-colors ${
                      isSelected
                        ? "border-accent bg-accent/5"
                        : "border-separator bg-surface hover:bg-surface-secondary/50"
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => onSelectJd(jd.id)}
                      className="flex min-w-0 flex-1 flex-col text-left focus-visible:outline-none"
                    >
                      <span className="truncate text-sm font-medium text-foreground">
                        {getJdLabel(jd)}
                      </span>
                      <span className="mt-0.5 truncate text-xs text-muted">
                        {[
                          getSourceBadge(jd.source_type),
                          jd.file_size_bytes
                            ? formatFileSize(jd.file_size_bytes)
                            : null,
                          jd.source_url,
                        ]
                          .filter(Boolean)
                          .join(" · ")}
                      </span>
                    </button>

                    <div className="flex items-center gap-2">
                      <StatusChip status={jd.status} size="sm" />
                      <Button
                        size="sm"
                        variant="ghost"
                        isPending={isDeletingThis}
                        isDisabled={deleteMutation.isPending}
                        onPress={() => deleteMutation.mutate(jd.id)}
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
              Selected Job Description Preview
            </h3>

            {detailQuery.isPending ? (
              <div className="space-y-2" role="status" aria-busy="true">
                <Skeleton className="h-24 w-full rounded-xl" />
              </div>
            ) : detailQuery.isError ? (
              <Alert status="danger" role="alert">
                <Alert.Indicator />
                <Alert.Content>
                  <Alert.Title>
                    Could not load job description details
                  </Alert.Title>
                  <Alert.Description>
                    {getApiErrorMessage(detailQuery.error)}
                  </Alert.Description>
                </Alert.Content>
              </Alert>
            ) : activeJd ? (
              isInProgressStatus(activeJd.status) ? (
                <Alert status="accent" role="status">
                  <Alert.Indicator />
                  <Alert.Content>
                    <Alert.Title>
                      {detailQuery.pollingTimedOut
                        ? "Extraction is taking longer than expected"
                        : activeJd.status === "queued"
                          ? "Job description queued for extraction"
                          : "Extracting structured job description..."}
                    </Alert.Title>
                    <Alert.Description>
                      {detailQuery.pollingTimedOut
                        ? "Auto-refresh paused after 3 minutes. Click refresh below to check status again."
                        : "We are extracting the role title, responsibilities, and required skills. This usually takes 3–15 seconds."}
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
              ) : activeJd.status === "failed" ? (
                <Alert status="danger" role="alert">
                  <Alert.Indicator />
                  <Alert.Content>
                    <Alert.Title>Job description extraction failed</Alert.Title>
                    <Alert.Description>
                      {activeJd.error_message ??
                        "We could not extract this job description. Please paste the text or upload a PDF."}
                    </Alert.Description>
                  </Alert.Content>
                </Alert>
              ) : activeJd.extracted_json ? (
                <ExtractedJdPreview jd={activeJd.extracted_json} />
              ) : null
            ) : null}
          </div>
        ) : null}
      </Card.Content>
    </Card>
  );
}
