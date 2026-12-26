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
  TextArea,
  TextField,
} from "@heroui/react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type KeyboardEvent, useId, useRef, useState } from "react";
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
    return `${jd.role_title}, ${jd.company_name}`;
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
    return "Sample role";
  }
  return "Pasted job description";
}

function getSourceBadge(sourceType: string): string {
  if (sourceType === "url") return "From a link";
  if (sourceType === "pdf") return "PDF";
  if (sourceType === "text") return "Pasted text";
  if (sourceType === "demo") return "Sample role";
  return sourceType;
}

function getJdMeta(jd: JobDescriptionSummary): string {
  return [
    getSourceBadge(jd.source_type),
    jd.file_size_bytes ? formatFileSize(jd.file_size_bytes) : null,
    jd.source_url,
  ]
    .filter(Boolean)
    .join(", ");
}

function ExtractedJdPreview({ jd }: { jd: ExtractedJobDescription }) {
  const combinedSkills = Array.from(
    new Set([...jd.required_skills, ...jd.tech_stack]),
  );
  const facts = [jd.company_name, jd.location, jd.experience_level].filter(
    Boolean,
  );

  return (
    <div className="space-y-6">
      <div>
        <p className="font-medium">{jd.role_title ?? "Role title not found"}</p>
        {facts.length > 0 ? (
          <p className="text-muted">{facts.join(", ")}</p>
        ) : null}
        {jd.role_summary ? (
          <p className="mt-2 max-w-[62ch] text-pretty">{jd.role_summary}</p>
        ) : null}
      </div>

      {combinedSkills.length > 0 ? (
        <div>
          <h4 className="font-medium">Skills and stack</h4>
          <p className="mt-1 max-w-[62ch] text-pretty text-muted">
            {combinedSkills.slice(0, 18).join(", ")}
            {combinedSkills.length > 18
              ? ` and ${combinedSkills.length - 18} more`
              : ""}
          </p>
        </div>
      ) : null}

      {jd.responsibilities.length > 0 ? (
        <div>
          <h4 className="font-medium">Responsibilities</h4>
          <ul className="mt-1 max-w-[62ch] list-disc space-y-1 pl-5 text-muted">
            {jd.responsibilities.slice(0, 4).map((resp, idx) => (
              <li key={idx}>{resp}</li>
            ))}
          </ul>
        </div>
      ) : null}

      {jd.interview_focus_areas.length > 0 ? (
        <div>
          <h4 className="font-medium">Likely to come up</h4>
          <ul className="mt-1 max-w-[62ch] list-disc space-y-1 pl-5 text-muted">
            {jd.interview_focus_areas.slice(0, 6).map((area, idx) => (
              <li key={idx}>{area}</li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

const JD_TABS = [
  { id: "url", label: "Job URL" },
  { id: "text", label: "Paste text" },
  { id: "pdf", label: "Upload PDF" },
] as const;

type JdTabId = (typeof JD_TABS)[number]["id"];

export function JdSection({ selectedJdId, onSelectJd }: JdSectionProps) {
  const queryClient = useQueryClient();
  const tabBaseId = useId();
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const [activeTab, setActiveTab] = useState<JdTabId>("url");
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

  const switchTab = (nextTab: JdTabId) => {
    setActiveTab(nextTab);
    setUrlError(null);
    setPdfError(null);
    setTextError(null);
  };

  const handleTabKeyDown = (
    event: KeyboardEvent<HTMLButtonElement>,
    index: number,
  ) => {
    let nextIndex: number | null = null;
    if (event.key === "ArrowRight") {
      nextIndex = (index + 1) % JD_TABS.length;
    } else if (event.key === "ArrowLeft") {
      nextIndex = (index - 1 + JD_TABS.length) % JD_TABS.length;
    } else if (event.key === "Home") {
      nextIndex = 0;
    } else if (event.key === "End") {
      nextIndex = JD_TABS.length - 1;
    }
    if (nextIndex !== null) {
      event.preventDefault();
      switchTab(JD_TABS[nextIndex].id);
      tabRefs.current[nextIndex]?.focus();
    }
  };

  const inputTabs = (
    <div className="w-full">
      <div
        role="tablist"
        aria-label="Job description input methods"
        className="flex gap-5 border-b border-separator"
      >
        {JD_TABS.map((tab, index) => {
          const isSelected = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              ref={(el) => {
                tabRefs.current[index] = el;
              }}
              id={`${tabBaseId}-tab-${tab.id}`}
              type="button"
              role="tab"
              aria-selected={isSelected}
              aria-controls={`${tabBaseId}-panel-${tab.id}`}
              tabIndex={isSelected ? 0 : -1}
              onClick={() => switchTab(tab.id)}
              onKeyDown={(e) => handleTabKeyDown(e, index)}
              className={`keyboard-focus relative -mb-px pb-2.5 text-sm transition-colors ${
                isSelected
                  ? "border-b-2 border-foreground font-medium text-foreground"
                  : "border-b-2 border-transparent text-muted hover:text-foreground"
              }`}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      {activeTab === "url" ? (
        <div
          id={`${tabBaseId}-panel-url`}
          role="tabpanel"
          aria-labelledby={`${tabBaseId}-tab-url`}
          className="mt-4"
        >
          <Form
            validationBehavior="aria"
            className="space-y-3"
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
                  onBlur={field.onBlur}
                  onChange={(val) => {
                    setUrlError(null);
                    field.onChange(val);
                  }}
                >
                  <Label>Job posting URL</Label>
                  <Input
                    ref={field.ref}
                    autoComplete="off"
                    spellCheck={false}
                    placeholder="https://jobs.ashbyhq.com/company/role"
                  />
                  <Description>
                    Works with public pages like Ashby, Greenhouse, Lever, and
                    Workday. For LinkedIn, use Paste text.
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
                  <Alert.Title>Could not read that link</Alert.Title>
                  <Alert.Description>{urlError}</Alert.Description>
                </Alert.Content>
              </Alert>
            ) : null}

            <div className="flex">
              <Button
                type="submit"
                size="sm"
                variant="secondary"
                isPending={urlMutation.isPending}
              >
                {({ isPending }) => (
                  <>
                    {isPending ? <InlineSpinner /> : null}
                    {isPending ? "Fetching URL…" : "Fetch job URL"}
                  </>
                )}
              </Button>
            </div>
          </Form>
        </div>
      ) : activeTab === "pdf" ? (
        <div
          id={`${tabBaseId}-panel-pdf`}
          role="tabpanel"
          aria-labelledby={`${tabBaseId}-tab-pdf`}
          className="mt-4"
        >
          <PdfUploadDropzone
            label="Upload job description PDF"
            description="Drop a PDF here or choose a file to upload immediately."
            isUploading={pdfMutation.isPending}
            errorMessage={pdfError}
            onUpload={async (file) => {
              setPdfError(null);
              await pdfMutation.mutateAsync(file);
            }}
          />
        </div>
      ) : (
        <div
          id={`${tabBaseId}-panel-text`}
          role="tabpanel"
          aria-labelledby={`${tabBaseId}-tab-text`}
          className="mt-4"
        >
          <Form
            validationBehavior="aria"
            className="space-y-3"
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
                  onBlur={field.onBlur}
                  onChange={(val) => {
                    setTextError(null);
                    field.onChange(val);
                  }}
                >
                  <div className="flex items-center justify-between gap-2">
                    <Label>Paste job description</Label>
                    <span className="text-xs tabular-nums text-muted">
                      {rawTextValue.trim().length.toLocaleString()} /{" "}
                      {MAX_JD_TEXT_CHARS.toLocaleString()}
                    </span>
                  </div>
                  <TextArea
                    ref={field.ref}
                    rows={5}
                    fullWidth
                    placeholder="Paste the full job description, including responsibilities and required skills…"
                  />
                  <Description>
                    Saved to your account. You can delete it at any time.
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

            <div className="flex">
              <Button
                type="submit"
                size="sm"
                variant="secondary"
                isPending={textMutation.isPending}
              >
                {({ isPending }) => (
                  <>
                    {isPending ? <InlineSpinner /> : null}
                    {isPending ? "Reading…" : "Save job description"}
                  </>
                )}
              </Button>
            </div>
          </Form>
        </div>
      )}
    </div>
  );

  return (
    <IntakeSectionShell
      title="Job description"
      description="Paste a job URL, paste the description text, or upload a PDF."
      inputSlot={inputTabs}
      savedLabel="Saved job descriptions"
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
      previewHeading="View extracted job details"
      detail={detailQuery}
      queuedTitle="This job is next in line"
      processingTitle="Reading the job description…"
      processingDescription="This usually takes 3 to 15 seconds. The page updates by itself."
      failedTitle="Could not read this job description"
      failedFallback="Paste the text or upload a PDF instead."
      renderReadyPreview={(detail) =>
        detail.extracted_json ? (
          <ExtractedJdPreview jd={detail.extracted_json} />
        ) : null
      }
    />
  );
}
