"use client";

import { InlineSpinner } from "@/components/inline-spinner";
import { IntakeSectionShell } from "@/components/intake/intake-section-shell";
import { PdfUploadDropzone } from "@/components/intake/pdf-upload-dropzone";
import { usePollingResource } from "@/hooks/use-polling-resource";
import { getApiErrorMessage } from "@/lib/api-client";
import {
  createJobDescriptionFromText,
  createJobDescriptionFromUrl,
  deleteJobDescription,
  type ExtractedJobDescription,
  formatFileSize,
  getJobDescription,
  getListPollInterval,
  intakeQueryKeys,
  type JobDescriptionDetail,
  type JobDescriptionSummary,
  listJobDescriptions,
  MAX_JD_TEXT_CHARS,
  MIN_JD_TEXT_CHARS,
  resolveEffectiveSelectionId,
  uploadJobDescriptionPdf,
  validateClientJdUrl,
} from "@/lib/intake-api";
import {
  Alert,
  Button,
  Description,
  FieldError,
  Form,
  Input,
  Label,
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
    return `Sample Role (${jd.demo_preset_id})`;
  }
  return "Pasted Job Description";
}

function getSourceBadge(sourceType: string): string {
  if (sourceType === "url") return "URL";
  if (sourceType === "pdf") return "PDF";
  if (sourceType === "text") return "Text";
  if (sourceType === "demo") return "Sample";
  return sourceType;
}

function getJdMeta(jd: JobDescriptionSummary): string {
  return [
    getSourceBadge(jd.source_type),
    jd.file_size_bytes ? formatFileSize(jd.file_size_bytes) : null,
    jd.source_url,
  ]
    .filter(Boolean)
    .join(" · ");
}

function ExtractedJdPreview({ jd }: { jd: ExtractedJobDescription }) {
  const combinedSkills = Array.from(
    new Set([...jd.required_skills, ...jd.tech_stack]),
  );
  const hasDetails =
    jd.responsibilities.length > 0 || jd.interview_focus_areas.length > 0;

  return (
    <div className="space-y-3.5">
      <div>
        <p className="text-sm font-semibold text-foreground">
          {jd.role_title ?? "Target Role"}
        </p>
        {jd.company_name || jd.location || jd.experience_level ? (
          <p className="mt-0.5 text-xs text-muted">
            {[jd.company_name, jd.location, jd.experience_level]
              .filter(Boolean)
              .join(" · ")}
          </p>
        ) : null}
      </div>

      {jd.role_summary ? (
        <p className="text-sm leading-relaxed text-foreground/90">
          {jd.role_summary}
        </p>
      ) : null}

      {combinedSkills.length > 0 ? (
        <div className="space-y-1">
          <p className="text-xs font-semibold text-foreground">
            Required skills &amp; stack ({combinedSkills.length})
          </p>
          <p className="text-xs leading-relaxed text-muted">
            {combinedSkills.slice(0, 18).join(" · ")}
            {combinedSkills.length > 18
              ? ` · +${combinedSkills.length - 18} more`
              : ""}
          </p>
        </div>
      ) : null}

      {hasDetails ? (
        <details className="group border-t border-separator pt-2.5">
          <summary className="flex min-h-7 cursor-pointer list-none items-center justify-between gap-2 rounded-md py-1 text-xs font-medium text-foreground transition-colors hover:text-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus [&::-webkit-details-marker]:hidden">
            <span>
              Role responsibilities &amp; focus areas (
              {jd.responsibilities.length})
            </span>
            <span className="text-muted group-open:hidden">Show</span>
            <span className="hidden text-muted group-open:inline">Hide</span>
          </summary>

          <div className="mt-3.5 space-y-3.5">
            {jd.responsibilities.length > 0 ? (
              <div className="space-y-1.5">
                <p className="text-xs font-semibold text-foreground">
                  Key responsibilities
                </p>
                <ul className="list-disc space-y-1 pl-4 text-xs leading-relaxed text-muted">
                  {jd.responsibilities.slice(0, 4).map((resp, idx) => (
                    <li key={idx}>{resp}</li>
                  ))}
                </ul>
              </div>
            ) : null}

            {jd.interview_focus_areas.length > 0 ? (
              <div className="space-y-1">
                <p className="text-xs font-semibold text-foreground">
                  Likely interview focus areas
                </p>
                <p className="text-xs leading-relaxed text-muted">
                  {jd.interview_focus_areas.slice(0, 6).join(" · ")}
                </p>
              </div>
            ) : null}
          </div>
        </details>
      ) : null}
    </div>
  );
}

export function JdSection({ selectedJdId, onSelectJd }: JdSectionProps) {
  const queryClient = useQueryClient();
  const [urlError, setUrlError] = useState<string | null>(null);
  const [pdfError, setPdfError] = useState<string | null>(null);
  const [textError, setTextError] = useState<string | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const jdsListQuery = useQuery({
    queryKey: intakeQueryKeys.jobDescriptions(),
    queryFn: ({ signal }) => listJobDescriptions(signal),
    refetchInterval: getListPollInterval,
  });

  const jds = jdsListQuery.data ?? [];
  const effectiveSelectedId = resolveEffectiveSelectionId(selectedJdId, jds);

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
    setUrlError(null);
    setPdfError(null);
    setTextError(null);
    setDeleteError(null);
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
    mode: "onBlur",
    reValidateMode: "onChange",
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
      setUrlError(getApiErrorMessage(err));
    },
  });

  const textMutation = useMutation({
    mutationFn: (rawText: string) => createJobDescriptionFromText(rawText),
    onSuccess: (created) => {
      textForm.reset();
      handleCreated(created);
    },
    onError: (err) => {
      setTextError(getApiErrorMessage(err));
    },
  });

  const pdfMutation = useMutation({
    mutationFn: (file: File) => uploadJobDescriptionPdf(file),
    onSuccess: (created) => {
      handleCreated(created);
    },
    onError: (err) => {
      setPdfError(getApiErrorMessage(err));
    },
  });

  const deleteMutation = useMutation({
    mutationFn: async (jdId: string) => {
      setDeleteError(null);
      await deleteJobDescription(jdId);
      return jdId;
    },
    onSuccess: (deletedId) => {
      const latestJds =
        queryClient.getQueryData<JobDescriptionSummary[]>(
          intakeQueryKeys.jobDescriptions(),
        ) ?? jds;
      queryClient.removeQueries({
        queryKey: intakeQueryKeys.jobDescription(deletedId),
      });
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.jobDescriptions(),
      });
      if (effectiveSelectedId === deletedId) {
        const nextJd = latestJds.find((item) => item.id !== deletedId);
        onSelectJd(nextJd?.id ?? null);
      }
    },
    onError: (err) => {
      setDeleteError(getApiErrorMessage(err));
    },
  });

  const rawTextValue =
    useWatch({ control: textForm.control, name: "rawText" }) ?? "";
  const deletingId = deleteMutation.isPending
    ? (deleteMutation.variables ?? null)
    : null;

  const inputTabs = (
    <Tabs
      className="w-full"
      defaultSelectedKey="url"
      onSelectionChange={() => {
        setUrlError(null);
        setPdfError(null);
        setTextError(null);
      }}
    >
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
            setUrlError(null);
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
                  setUrlError(null);
                  field.onChange(val);
                }}
              >
                <Label>Job Posting URL</Label>
                <Input
                  ref={field.ref}
                  autoComplete="off"
                  spellCheck={false}
                  placeholder="https://jobs.ashbyhq.com/… or Greenhouse, Lever, company careers"
                />
                <Description>
                  Works with public career pages (Ashby, Greenhouse, Lever,
                  Workday, YC). For LinkedIn postings, use Paste Text or Upload
                  PDF.
                </Description>
                {fieldState.error ? (
                  <FieldError>{fieldState.error.message}</FieldError>
                ) : null}
              </TextField>
            )}
          />

          {urlError ? (
            <Alert status="danger" role="alert">
              <Alert.Indicator />
              <Alert.Content>
                <Alert.Title>Could not extract job URL</Alert.Title>
                <Alert.Description>{urlError}</Alert.Description>
              </Alert.Content>
            </Alert>
          ) : null}

          <div className="flex justify-end">
            <Button
              type="submit"
              variant="primary"
              size="sm"
              isPending={urlMutation.isPending}
              className="rounded-lg"
            >
              {({ isPending }) => (
                <>
                  {isPending ? <InlineSpinner /> : null}
                  {isPending
                    ? "Fetching posting…"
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
          description="We extract role title, company context, required skills, and responsibilities."
          consentLabel="I consent to Caliber AI storing this job description PDF and extracting role details for my mock interviews. I can delete it at any time."
          uploadButtonLabel="Upload & Extract JD PDF"
          isUploading={pdfMutation.isPending}
          errorMessage={pdfError}
          onUpload={async (file) => {
            setPdfError(null);
            await pdfMutation.mutateAsync(file);
          }}
        />
      </Tabs.Panel>

      <Tabs.Panel id="text" className="pt-4">
        <Form
          validationBehavior="aria"
          className="space-y-4"
          onSubmit={textForm.handleSubmit((values) => {
            setTextError(null);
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
                  setTextError(null);
                  field.onChange(val);
                }}
              >
                <div className="flex items-center justify-between gap-2">
                  <Label>Job Description Text</Label>
                  <span className="font-mono text-xs tabular-nums text-muted">
                    {rawTextValue.trim().length.toLocaleString()} /{" "}
                    {MAX_JD_TEXT_CHARS.toLocaleString()}
                  </span>
                </div>
                <TextArea
                  ref={field.ref}
                  rows={6}
                  fullWidth
                  placeholder="Paste the full role title, responsibilities, required skills, and tech stack…"
                />
                <Description>
                  Saved to your account to tailor interview topics. You can
                  delete it at any time.
                </Description>
                {fieldState.error ? (
                  <FieldError>{fieldState.error.message}</FieldError>
                ) : null}
              </TextField>
            )}
          />

          {textError ? (
            <Alert status="danger" role="alert">
              <Alert.Indicator />
              <Alert.Content>
                <Alert.Title>Could not submit job description</Alert.Title>
                <Alert.Description>{textError}</Alert.Description>
              </Alert.Content>
            </Alert>
          ) : null}

          <div className="flex justify-end">
            <Button
              type="submit"
              variant="primary"
              size="sm"
              isPending={textMutation.isPending}
              className="rounded-lg"
            >
              {({ isPending }) => (
                <>
                  {isPending ? <InlineSpinner /> : null}
                  {isPending ? "Extracting…" : "Extract Job Description"}
                </>
              )}
            </Button>
          </div>
        </Form>
      </Tabs.Panel>
    </Tabs>
  );

  return (
    <IntakeSectionShell
      title="Target Job Description"
      description="Fetch a public job posting URL, upload a PDF, or paste the role description."
      inputSlot={inputTabs}
      listHeading="Saved job descriptions"
      emptyMessage="No job descriptions added yet. Paste a job URL, upload a PDF, paste text, or load a sample role above."
      itemKind="job description"
      items={jds}
      isListPending={jdsListQuery.isPending}
      isListError={jdsListQuery.isError}
      listError={jdsListQuery.error}
      onRetryList={() => void jdsListQuery.refetch()}
      selectedId={effectiveSelectedId}
      onSelect={onSelectJd}
      getItemLabel={getJdLabel}
      getItemMeta={getJdMeta}
      deletingId={deletingId}
      isDeletePending={deleteMutation.isPending}
      deleteError={deleteError}
      onDelete={(id) => deleteMutation.mutate(id)}
      previewHeading="Selected role summary"
      detail={detailQuery}
      queuedTitle="Job description queued for extraction"
      processingTitle="Extracting structured role requirements…"
      processingDescription="Identifying role title, responsibilities, and required skills. This usually takes 3–15 seconds."
      failedTitle="Job description extraction failed"
      failedFallback="We could not extract this job description. Please paste the text or upload a PDF."
      renderReadyPreview={(detail) =>
        detail.extracted_json ? (
          <ExtractedJdPreview jd={detail.extracted_json} />
        ) : null
      }
    />
  );
}
