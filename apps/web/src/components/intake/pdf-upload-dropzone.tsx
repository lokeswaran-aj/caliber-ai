"use client";

import { InlineSpinner } from "@/components/inline-spinner";
import { formatFileSize, MAX_PDF_UPLOAD_BYTES } from "@/lib/intake-api";
import { Alert, Button } from "@heroui/react";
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
  isUploading,
  errorMessage,
  onUpload,
  disabled = false,
}: PdfUploadDropzoneProps) {
  const descriptionId = useId();
  const limitsId = useId();
  const errorId = useId();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [uploadingFile, setUploadingFile] = useState<File | null>(null);
  const [clientError, setClientError] = useState<string | null>(null);
  const [statusAnnouncement, setStatusAnnouncement] = useState("");
  const [isDragging, setIsDragging] = useState(false);

  const isLocked = disabled || isUploading;

  const openFilePicker = () => {
    if (!isLocked) {
      fileInputRef.current?.click();
    }
  };

  const handleFilePicked = async (file: File | null) => {
    if (!file || isLocked) {
      return;
    }
    const validationError = validateClientPdf(file);
    if (validationError) {
      setClientError(validationError);
      setStatusAnnouncement(validationError);
      return;
    }
    setClientError(null);
    setUploadingFile(file);
    setStatusAnnouncement(
      `Uploading ${file.name}, ${formatFileSize(file.size)}…`,
    );
    try {
      await onUpload(file);
      setStatusAnnouncement(`${file.name} uploaded.`);
    } catch {
      // Error feedback is handled via the parent's errorMessage prop.
    } finally {
      setUploadingFile(null);
    }
  };

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    const picked = event.target.files?.[0] ?? null;
    event.target.value = "";
    void handleFilePicked(picked);
  };

  const handleDropzoneClick = (event: MouseEvent<HTMLDivElement>) => {
    if (isLocked) {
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
    void handleFilePicked(event.dataTransfer.files?.[0] ?? null);
  };

  const activeError = clientError ?? errorMessage ?? null;
  const chooseDescribedBy = [
    descriptionId,
    limitsId,
    activeError ? errorId : null,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <div className="space-y-3">
      <div
        onClick={handleDropzoneClick}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
        className={`flex flex-col items-center justify-center rounded-lg border border-dashed px-4 py-5 text-center transition-colors ${
          isDragging
            ? "border-foreground bg-surface-tertiary"
            : isUploading
              ? "border-border bg-surface-secondary/60"
              : "cursor-pointer border-field-border bg-background hover:border-foreground hover:bg-surface-secondary/50"
        } ${isLocked ? "cursor-not-allowed opacity-75" : ""}`}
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

        {isUploading ? (
          <div className="flex flex-col items-center gap-2 py-2">
            <InlineSpinner className="size-5" />
            <p className="text-sm font-medium">
              Uploading {uploadingFile?.name ?? "PDF"}…
            </p>
            <p className="text-xs text-muted">
              Sending your file to Caliber for extraction.
            </p>
          </div>
        ) : (
          <>
            <p className="text-sm font-medium">{label}</p>
            <p
              id={descriptionId}
              className="mt-0.5 max-w-md text-xs text-muted"
            >
              {description}
            </p>

            <div className="mt-3 flex items-center gap-2.5">
              <Button
                type="button"
                size="sm"
                variant="outline"
                aria-describedby={chooseDescribedBy}
                isDisabled={isLocked}
                onPress={openFilePicker}
                className="bg-background"
              >
                Choose PDF
              </Button>
              <p id={limitsId} className="text-xs text-muted">
                PDF up to 10 MB
              </p>
            </div>
          </>
        )}
      </div>

      <span className="sr-only" aria-live="polite">
        {statusAnnouncement}
      </span>

      {activeError ? (
        <Alert id={errorId} status="danger" role="alert">
          <Alert.Indicator />
          <Alert.Content>
            <Alert.Title>Could not use that PDF</Alert.Title>
            <Alert.Description>{activeError}</Alert.Description>
          </Alert.Content>
        </Alert>
      ) : null}
    </div>
  );
}
