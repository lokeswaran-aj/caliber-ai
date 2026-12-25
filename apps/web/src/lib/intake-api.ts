"use client";

import { apiClient } from "@/lib/api-client";

export const PDF_UPLOAD_TIMEOUT_MS = 120_000;
export const MAX_PDF_UPLOAD_BYTES = 10 * 1024 * 1024;

export type DocumentStatus = "queued" | "processing" | "ready" | "failed";
export type InterviewStatus = "queued" | "generating_plan" | "ready" | "failed";
export type IntakeStatus = DocumentStatus | InterviewStatus;

export interface ResumeBasics {
  full_name: string | null;
  headline: string | null;
  location: string | null;
  summary: string | null;
  links: string[];
}

export interface ResumeExperience {
  company: string | null;
  role: string | null;
  location: string | null;
  start_date: string | null;
  end_date: string | null;
  highlights: string[];
}

export interface ResumeProject {
  name: string | null;
  role_or_context: string | null;
  technologies: string[];
  highlights: string[];
}

export interface ResumeEducation {
  institution: string | null;
  degree: string | null;
  start_date: string | null;
  end_date: string | null;
  gpa_or_score: string | null;
}

export interface ResumeSkillGroup {
  category: string | null;
  items: string[];
}

export interface ExtractedResume {
  basics: ResumeBasics;
  experience: ResumeExperience[];
  projects: ResumeProject[];
  education: ResumeEducation[];
  skills: ResumeSkillGroup[];
  achievements: string[];
}

export interface ResumeSummary {
  id: string;
  source_type: string;
  demo_preset_id: string | null;
  original_filename: string | null;
  file_size_bytes: number | null;
  status: DocumentStatus;
  error_message: string | null;
  candidate_name: string | null;
  headline: string | null;
  created_at: string;
  updated_at: string;
}

export interface ResumeDetail extends ResumeSummary {
  extracted_json: ExtractedResume | null;
}

export interface ResumeListResponse {
  items: ResumeSummary[];
}

export const intakeQueryKeys = {
  resumes: () => ["resumes"] as const,
  resume: (id: string) => ["resumes", id] as const,
};

export function isInProgressStatus(status: string | undefined | null): boolean {
  return (
    status === "queued" ||
    status === "processing" ||
    status === "generating_plan"
  );
}

export function isTerminalStatus(status: string | undefined | null): boolean {
  return status === "ready" || status === "failed";
}

export function formatFileSize(bytes: number | null | undefined): string {
  if (!bytes || bytes <= 0) {
    return "—";
  }
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export async function listResumes(
  signal?: AbortSignal,
): Promise<ResumeSummary[]> {
  const { data } = await apiClient.get<ResumeListResponse>("/api/resumes", {
    signal,
  });
  return data.items;
}

export async function getResume(
  resumeId: string,
  signal?: AbortSignal,
): Promise<ResumeDetail> {
  const { data } = await apiClient.get<ResumeDetail>(
    `/api/resumes/${resumeId}`,
    { signal },
  );
  return data;
}

export async function uploadResume(file: File): Promise<ResumeDetail> {
  const formData = new FormData();
  formData.append("file", file);
  const { data } = await apiClient.post<ResumeDetail>(
    "/api/resumes",
    formData,
    {
      timeout: PDF_UPLOAD_TIMEOUT_MS,
      headers: {
        "Content-Type": "multipart/form-data",
      },
    },
  );
  return data;
}

export async function deleteResume(resumeId: string): Promise<void> {
  await apiClient.delete(`/api/resumes/${resumeId}`);
}
