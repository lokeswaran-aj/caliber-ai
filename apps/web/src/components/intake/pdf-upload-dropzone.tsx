"use client";

import { formatFileSize, MAX_PDF_UPLOAD_BYTES } from "@/lib/intake-api";
import { Alert, Button, Checkbox, Spinner } from "@heroui/react";
import { type ChangeEvent, type DragEvent, useId, useRef, useState } from "react";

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
  const inputId = useId();
  const consentId = useId();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [clientError, setClientError] = useState<string | null>(null);
  const [hasConsent, setHasConsent] = useState(false);
  const [isDragging, setIsDragging] = useState(false);

  const pickFile = (file: File | null) => {
    if (!file) {
      return;
    }
    const validationError = validateClientPdf(file);
    if (validationError) {
      setClientError(validationError);
      setSelectedFile(null);
      return;
    }
    setClientError(null);
    setSelectedFile(file);
  };

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    pickFile(event.target.files?.[0] ?? null);
    // Reset input value so selecting the same file again still fires onChange.
    event.target.value = "";
  };

  const handleDragOver = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    if (!disabled && !isUploading) {
      setIsDragging(true);
    }
  };

  const handleDragLeave = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setIsDragging(false);
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setIsDragging(false);
    if (disabled || isUploading) {
      return;
    }
    pickFile(event.dataTransfer.files?.[0] ?? null);
  };

  const handleUploadClick = async () => {
    if (!selectedFile || !hasConsent || isUploading || disabled) {
      return;
    }
    try {
      await onUpload(selectedFile);
      setSelectedFile(null);
      setClientError(null);
    } catch {
      // Error feedback is handled via the parent's errorMessage prop.
    }
  };

  const activeError = clientError ?? errorMessage ?? null;
  const canSubmit = Boolean(selectedFile) && hasConsent && !isUploading && !disabled;

  return (
    <div className="space-y-4">
      <div
        role="button"
        tabIndex={disabled || isUploading ? -1 : 0}
        aria-label={label}
        onClick={() => {
          if (!disabled && !isUploading) {
            fileInputRef.current?.click();
          }
        }}
        onKeyDown={(event) => {
          if (
            (event.key === "Enter" || event.key === " ") &&
            !disabled &&
            !isUploading
          ) {
            event.preventDefault();
            fileInputRef.current?.click();
          }
        }}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
        className={`flex flex-col items-center justify-center rounded-xl border-2 border-dashed px-5 py-7 text-center transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent ${
          isDragging
            ? "border-accent bg-accent/5"
            : "border-separator bg-surface-secondary/50 hover:border-muted"
        } ${disabled || isUploading ? "cursor-not-allowed opacity-60" : "cursor-pointer"}`}
      >
        <input
          ref={fileInputRef}
          id={inputId}
          type="file"
          accept=".pdf,application/pdf"
          className="sr-only"
          disabled={disabled || isUploading}
          onChange={handleFileChange}
        />

        <div className="mb-2 flex size-10 items-center justify-center rounded-full bg-surface text-foreground shadow-xs">
          <svg
            aria-hidden="true"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth={1.75}
            className="size-5"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              d="M12 16V4m0 0-4 4m4-4 4 4M4 16.5v1.75A1.75 1.75 0 0 0 5.75 20h12.5A1.75 1.75 0 0 0 20 18.25V16.5"
            />
          </svg>
        </div>

        <p className="text-sm font-medium text-foreground">{label}</p>
        <p className="mt-1 text-xs text-muted">{description}</p>

        {selectedFile ? (
          <div className="mt-3 flex flex-wrap items-center justify-center gap-2 rounded-lg bg-surface px-3 py-1.5 text-xs text-foreground shadow-xs">
            <span className="max-w-[220px] truncate font-medium">
              {selectedFile.name}
            </span>
            <span className="text-muted">
              ({formatFileSize(selectedFile.size)})
            </span>
            <button
              type="button"
              onClick={(event) => {
                event.stopPropagation();
                setSelectedFile(null);
                setClientError(null);
              }}
              className="ml-1 text-muted underline-offset-2 hover:text-foreground hover:underline"
            >
              Change
            </button>
          </div>
        ) : (
          <p className="mt-2 text-xs text-muted">
            PDF only &middot; Up to 10 MB
          </p>
        )}
      </div>

      <Checkbox
        id={consentId}
        isSelected={hasConsent}
        onChange={setHasConsent}
        isDisabled={disabled || isUploading}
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
        <Alert status="danger" role="alert">
          <Alert.Indicator />
          <Alert.Content>
            <Alert.Title>Upload error</Alert.Title>
            <Alert.Description>{activeError}</Alert.Description>
          </Alert.Content>
        </Alert>
      ) : null}

      <div className="flex justify-end">
        <Button
          variant="primary"
          size="sm"
          isDisabled={!canSubmit}
          isPending={isUploading}
          onPress={() => void handleUploadClick()}
        >
          {({ isPending }) => (
            <>
              {isPending ? <Spinner color="current" size="sm" /> : null}
              {isPending ? "Uploading PDF..." : uploadButtonLabel}
            </>
          )}
        </Button>
      </div>
    </div>
  );
}
