"use client";

import { InlineSpinner } from "@/components/inline-spinner";
import { formatFileSize, MAX_PDF_UPLOAD_BYTES } from "@/lib/intake-api";
import { Alert, Button, Checkbox } from "@heroui/react";
import {
  type ChangeEvent,
  type DragEvent,
  type MouseEvent,
  useId,
  useRef,
  useState,
} from "react";

export interface PdfUploadDropzoneProps {
  label: string;
  description: string;
  consentLabel: string;
  uploadButtonLabel: string;
  isUploading: boolean;
  errorMessage?: string | null;
  onUpload: (file: File) => Promise<void> | void;
  disabled?: boolean;
}

function validateClientPdf(file: File): string | null {
  if (!file.name.toLowerCase().endsWith(".pdf")) {
    return "Only PDF (.pdf) files are supported.";
  }
  if (file.size === 0) {
    return "The selected PDF file is empty.";
  }
  if (file.size > MAX_PDF_UPLOAD_BYTES) {
    return "PDF file exceeds the 10 MB upload limit.";
  }
  return null;
}

export function PdfUploadDropzone({
  label,
  description,
  consentLabel,
  uploadButtonLabel,
  isUploading,
  errorMessage,
  onUpload,
  disabled = false,
}: PdfUploadDropzoneProps) {
  const consentId = useId();
  const descriptionId = useId();
  const limitsId = useId();
  const errorId = useId();
  const readinessHintId = useId();
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const chooseButtonRef = useRef<HTMLButtonElement | null>(null);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [clientError, setClientError] = useState<string | null>(null);
  const [statusAnnouncement, setStatusAnnouncement] = useState("");
  const [hasConsent, setHasConsent] = useState(false);
  const [isDragging, setIsDragging] = useState(false);

  const isLocked = disabled || isUploading;

  const openFilePicker = () => {
    if (!isLocked) {
      fileInputRef.current?.click();
    }
  };

  const pickFile = (file: File | null) => {
    if (!file) {
      return;
    }
    const validationError = validateClientPdf(file);
    if (validationError) {
      setClientError(validationError);
      setSelectedFile(null);
      setStatusAnnouncement(validationError);
      return;
    }
    setClientError(null);
    setSelectedFile(file);
    setStatusAnnouncement(
      `Selected ${file.name}, ${formatFileSize(file.size)}.`,
    );
  };

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    pickFile(event.target.files?.[0] ?? null);
    event.target.value = "";
  };

  const handleDropzoneClick = (event: MouseEvent<HTMLDivElement>) => {
    if (isLocked || selectedFile) {
      return;
    }
    const target = event.target as HTMLElement | null;
    if (target?.closest("button, a, input, label")) {
      return;
    }
    openFilePicker();
  };

  const handleDragOver = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    if (!isLocked) {
      setIsDragging(true);
    }
  };

  const handleDragLeave = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    if (event.currentTarget.contains(event.relatedTarget as Node | null)) {
      return;
    }
    setIsDragging(false);
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setIsDragging(false);
    if (isLocked) {
      return;
    }
    pickFile(event.dataTransfer.files?.[0] ?? null);
  };

  const handleRemoveFile = () => {
    setSelectedFile(null);
    setClientError(null);
    setStatusAnnouncement("Selected file removed.");
    requestAnimationFrame(() => {
      chooseButtonRef.current?.focus();
    });
  };

  const handleUploadClick = async () => {
    if (!selectedFile || !hasConsent || isLocked) {
      return;
    }
    try {
      await onUpload(selectedFile);
      setSelectedFile(null);
      setClientError(null);
      setStatusAnnouncement("PDF uploaded.");
    } catch {
      // Error feedback is handled via the parent's errorMessage prop.
    }
  };

  const activeError = clientError ?? errorMessage ?? null;
  const canSubmit = Boolean(selectedFile) && hasConsent && !isLocked;
  const chooseDescribedBy = [
    descriptionId,
    limitsId,
    activeError ? errorId : null,
  ]
    .filter(Boolean)
    .join(" ");

  const readinessHint = !selectedFile
    ? "Choose a PDF and confirm permission above to upload."
    : !hasConsent
      ? "Confirm permission above to enable upload."
      : null;

  return (
    <div className="space-y-4">
      <div
        onClick={handleDropzoneClick}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
        className={`flex flex-col items-center justify-center rounded-lg border border-dashed px-5 py-6 text-center transition-colors ${
          isDragging
            ? "border-accent bg-accent-soft"
            : selectedFile
              ? "border-border bg-surface"
              : "cursor-pointer border-field-border bg-surface/75 hover:border-foreground/35 hover:bg-surface"
        } ${isLocked ? "cursor-not-allowed opacity-60" : ""}`}
      >
        <input
          ref={fileInputRef}
          type="file"
          accept=".pdf,application/pdf"
          aria-label={label}
          tabIndex={-1}
          className="sr-only"
          disabled={isLocked}
          onChange={handleFileChange}
        />

        <div className="mb-2 text-muted">
          <svg
            aria-hidden="true"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth={1.75}
            className="size-4"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              d="M12 16V4m0 0-4 4m4-4 4 4M4 16.5v1.75A1.75 1.75 0 0 0 5.75 20h12.5A1.75 1.75 0 0 0 20 18.25V16.5"
            />
          </svg>
        </div>

        <p className="text-sm font-medium text-foreground">{label}</p>
        <p id={descriptionId} className="mt-1 max-w-md text-xs text-muted">
          {description}
        </p>

        {selectedFile ? (
          <div className="mt-3.5 flex flex-wrap items-center justify-center gap-1.5 rounded-lg border border-border bg-surface px-3 py-1.5 text-xs text-foreground">
            <span className="max-w-56 truncate font-medium">
              {selectedFile.name}
            </span>
            <span className="font-mono tabular-nums text-muted">
              {formatFileSize(selectedFile.size)}
            </span>
            <button
              type="button"
              disabled={isLocked}
              aria-label={`Replace ${selectedFile.name}`}
              onClick={openFilePicker}
              className="inline-flex min-h-7 items-center rounded-md px-2 text-xs font-medium text-foreground transition-colors hover:bg-surface-secondary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
            >
              Replace
            </button>
            <button
              type="button"
              disabled={isLocked}
              aria-label={`Remove ${selectedFile.name}`}
              onClick={handleRemoveFile}
              className="inline-flex min-h-7 items-center rounded-md px-2 text-xs font-medium text-muted transition-colors hover:bg-surface-secondary hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
            >
              Remove
            </button>
          </div>
        ) : (
          <div className="mt-3.5 flex flex-col items-center gap-1.5">
            <Button
              ref={chooseButtonRef}
              type="button"
              size="sm"
              variant="secondary"
              aria-describedby={chooseDescribedBy}
              isDisabled={isLocked}
              onPress={openFilePicker}
              className="rounded-lg"
            >
              Choose PDF File
            </Button>
            <p id={limitsId} className="text-xs text-muted">
              PDF only &middot; Up to 10 MB
            </p>
          </div>
        )}
      </div>

      <span className="sr-only" aria-live="polite">
        {statusAnnouncement}
      </span>

      <Checkbox
        id={consentId}
        isSelected={hasConsent}
        onChange={setHasConsent}
        isDisabled={isLocked}
      >
        <Checkbox.Content className="items-start">
          <Checkbox.Control className="mt-0.5 shrink-0">
            <Checkbox.Indicator />
          </Checkbox.Control>
          <span className="text-xs leading-relaxed text-muted">
            {consentLabel}
          </span>
        </Checkbox.Content>
      </Checkbox>

      {activeError ? (
        <Alert id={errorId} status="danger" role="alert">
          <Alert.Indicator />
          <Alert.Content>
            <Alert.Title>Upload error</Alert.Title>
            <Alert.Description>{activeError}</Alert.Description>
          </Alert.Content>
        </Alert>
      ) : null}

      <div className="flex flex-wrap items-center justify-between gap-3">
        {readinessHint ? (
          <p id={readinessHintId} className="text-xs text-muted">
            {readinessHint}
          </p>
        ) : (
          <span />
        )}
        <Button
          variant="primary"
          size="sm"
          aria-describedby={readinessHint ? readinessHintId : undefined}
          isDisabled={!canSubmit}
          isPending={isUploading}
          onPress={() => void handleUploadClick()}
          className="rounded-lg"
        >
          {({ isPending }) => (
            <>
              {isPending ? <InlineSpinner /> : null}
              {isPending ? "Uploading PDF…" : uploadButtonLabel}
            </>
          )}
        </Button>
      </div>
    </div>
  );
}
