"use client";

import { apiClient } from "@/lib/api-client";

export const PDF_UPLOAD_TIMEOUT_MS = 120_000;
export const MAX_PDF_UPLOAD_BYTES = 10 * 1024 * 1024;
export const MIN_JD_TEXT_CHARS = 50;
export const MAX_JD_TEXT_CHARS = 40_000;
export const MAX_JD_URL_LENGTH = 2048;
export const CONSENT_VERSION = "2026-01";
export const RECORDING_CONSENT_VERSION = "v1";
export const LIST_POLL_INTERVAL_MS = 2_000;

export const LINKEDIN_URL_ERROR_MESSAGE =
  "Caliber can’t read LinkedIn links. Paste the job description as text, or upload it as a PDF.";

export type DocumentStatus = "queued" | "processing" | "ready" | "failed";
export type InterviewStatus =
  | "queued"
  | "generating_plan"
  | "ready"
  | "in_progress"
  | "completed"
  | "failed";
export type ReportStatus =
  | "pending"
  | "generating"
  | "ready"
  | "too_short"
  | "failed";
export type DebriefStatus = "pending" | "generating" | "ready" | "failed";
export type ReportVerdict =
  | "strong_hire"
  | "hire"
  | "lean_hire"
  | "lean_no_hire"
  | "no_hire";
export type TopicCategory =
  | "resume_deep_dive"
  | "jd_technical"
  | "memory_probe";
export type MemoryStatus = "active" | "resolved" | "dismissed";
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

export interface ExtractedJobDescription {
  role_title: string | null;
  company_name: string | null;
  company_summary: string | null;
  location: string | null;
  experience_level: string | null;
  employment_type: string | null;
  role_summary: string | null;
  responsibilities: string[];
  required_skills: string[];
  preferred_skills: string[];
  tech_stack: string[];
  interview_focus_areas: string[];
}

export interface JobDescriptionSummary {
  id: string;
  source_type: string;
  demo_preset_id: string | null;
  source_url: string | null;
  original_filename: string | null;
  file_size_bytes: number | null;
  status: DocumentStatus;
  error_message: string | null;
  role_title: string | null;
  company_name: string | null;
  created_at: string;
  updated_at: string;
}

export interface JobDescriptionDetail extends JobDescriptionSummary {
  extracted_json: ExtractedJobDescription | null;
}

export interface JobDescriptionListResponse {
  items: JobDescriptionSummary[];
}

export interface DemoPresetSummary {
  preset_id: string;
  label: string;
  role_title: string;
  company_name: string;
  description: string;
}

export interface DemoPresetListResponse {
  items: DemoPresetSummary[];
}

export interface ApplyDemoPresetResponse {
  preset_id: string;
  resume: ResumeDetail;
  job_description: JobDescriptionDetail;
}

export interface InterviewSummary {
  id: string;
  resume_id: string | null;
  job_description_id: string | null;
  parent_interview_id: string | null;
  round_number: number;
  role_title: string;
  company_name: string | null;
  target_duration_min: number;
  status: InterviewStatus;
  error_message: string | null;
  started_at: string | null;
  ended_at: string | null;
  created_at: string;
  updated_at: string;
  report_status: ReportStatus | null;
  overall_score: number | null;
  verdict: ReportVerdict | null;
  has_audio: boolean;
}

export interface RubricScores {
  technical_depth: number;
  problem_solving: number;
  communication: number;
  system_design: number | null;
}

export interface EvidenceMoment {
  turn_index: number;
  offset_sec: number;
  speaker: "candidate" | "interviewer";
  quote: string;
  note: string;
}

export interface TopicEvaluation {
  topic_id: string;
  title: string;
  category: TopicCategory;
  score: number;
  nudge_count: number;
  stuck_count: number;
  covered: boolean;
  what_went_well: string[];
  gaps: string[];
  ideal_answer: string;
  evidence: EvidenceMoment[];
}

export interface MemoryFinding {
  topic: string;
  past_mistake: string;
  expected_mastery: string;
  topic_id: string | null;
}

export interface MemoryResolution {
  memory_id: string | null;
  topic: string;
  resolved: boolean;
  evidence_note: string;
}

export interface InterviewReportData {
  overall_score: number;
  verdict: ReportVerdict;
  executive_summary: string;
  rubric: RubricScores;
  strengths: string[];
  improvements: string[];
  topics: TopicEvaluation[];
  total_nudges: number;
  total_stuck: number;
  next_round_focus: string[];
  extracted_memories?: MemoryFinding[];
  memory_resolutions?: MemoryResolution[];
  debrief_segments?: string[];
}

export interface TranscriptTurn {
  turn_index: number;
  speaker: "interviewer" | "candidate" | string;
  content: string;
  start_offset_sec: number | null;
  end_offset_sec: number | null;
  topic_id: string | null;
  interrupted: boolean;
}

export interface InterviewEvent {
  event_index: number;
  event_type: string;
  phase: string | null;
  topic_id: string | null;
  offset_sec: number;
  summary: string | null;
}

export interface InterviewReportResponse {
  interview_id: string;
  parent_interview_id: string | null;
  round_number: number;
  parent_score: number | null;
  parent_round_number: number | null;
  can_retake: boolean;
  role_title: string;
  company_name: string | null;
  target_duration_min: number;
  interview_status: InterviewStatus;
  started_at: string | null;
  ended_at: string | null;
  report_status: ReportStatus;
  duration_sec: number | null;
  has_audio: boolean;
  audio_url: string | null;
  debrief_status?: DebriefStatus | null;
  has_debrief_audio?: boolean;
  debrief_audio_url?: string | null;
  debrief_duration_sec?: number | null;
  debrief_error_message?: string | null;
  too_short_reason: string | null;
  error_message: string | null;
  can_retry?: boolean;
  report: InterviewReportData | null;
  turns: TranscriptTurn[];
  events: InterviewEvent[];
}

export interface UserMemory {
  id: string;
  topic: string;
  past_mistake: string;
  expected_mastery: string;
  status: MemoryStatus;
  occurrence_count: number;
  source_interview_id: string | null;
  source_role_title: string | null;
  source_company_name: string | null;
  resolved_interview_id: string | null;
  resolved_role_title: string | null;
  resolved_company_name: string | null;
  last_seen_interview_id: string | null;
  last_seen_at: string;
  resolved_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface MemoryCounts {
  active: number;
  resolved: number;
  dismissed: number;
  total: number;
}

export interface MemoryListResponse {
  items: UserMemory[];
  counts: MemoryCounts;
}

export interface RetakeInterviewPayload {
  target_duration_min?: number;
}

export interface InterviewDetail extends InterviewSummary {
  recording_consent_accepted_at: string | null;
  recording_consent_version: string | null;
}

export interface JoinInterviewPayload {
  recording_consent_accepted?: boolean;
  recording_consent_version?: string;
}

export interface EndInterviewPayload {
  only_if_ready?: boolean;
}

export interface JoinInterviewResponse {
  server_url: string;
  participant_token: string;
  room_name: string;
  reconnect_grace_seconds: number;
  is_rejoin: boolean;
}

export interface InterviewListResponse {
  items: InterviewSummary[];
}

export interface CreateInterviewPayload {
  resume_id: string;
  job_description_id: string;
  target_duration_min: number;
}

export const intakeQueryKeys = {
  resumes: () => ["resumes"] as const,
  resume: (id: string) => ["resumes", id] as const,
  jobDescriptions: () => ["job-descriptions"] as const,
  jobDescription: (id: string) => ["job-descriptions", id] as const,
  demoPresets: () => ["demo-presets"] as const,
  interviews: () => ["interviews"] as const,
  interview: (id: string) => ["interviews", id] as const,
  interviewReport: (id: string) => ["interviews", id, "report"] as const,
  memories: () => ["memories"] as const,
  memoriesByStatus: (status: MemoryStatus | "all") =>
    ["memories", status] as const,
};

export function isReportPendingStatus(
  status: string | undefined | null,
): boolean {
  return status === "pending" || status === "generating";
}

export function isDebriefPendingStatus(
  status: string | undefined | null,
): boolean {
  return status === "pending" || status === "generating";
}

export function isInProgressStatus(status: string | undefined | null): boolean {
  return (
    status === "queued" ||
    status === "processing" ||
    status === "generating_plan"
  );
}

export function isTerminalStatus(status: string | undefined | null): boolean {
  return (
    status === "ready" ||
    status === "in_progress" ||
    status === "completed" ||
    status === "failed"
  );
}

/**
 * Shared selection rule across Step 1, Step 2, and Step 3:
 * Never fall back to `items[0]` when an explicit ID has been selected (for example,
 * immediately after an upload before the list query refreshes).
 */
export function resolveEffectiveSelectionId<T extends { id: string }>(
  explicitId: string | null,
  items: readonly T[],
): string | null {
  if (explicitId !== null) {
    return explicitId;
  }
  return items[0]?.id ?? null;
}

const MAX_LIST_POLL_DURATION_MS = 3 * 60 * 1000;
const listPollStartTimes = new WeakMap<object, number>();

/**
 * TanStack Query `refetchInterval` callback for list queries: polls every 2s while any
 * row is still queued/processing/generating_plan, and stops on errors, completion, or
 * after 3 minutes of continuous polling for the current in-progress cycle.
 * Resets cleanly once all rows reach a terminal state so later uploads poll normally.
 */
export function getListPollInterval<
  T extends { status: string; report_status?: string | null },
>(query: { state: { data?: T[]; error?: unknown } }): number | false {
  if (query.state.error) {
    listPollStartTimes.delete(query);
    return false;
  }
  const items = query.state.data;
  if (!items || items.length === 0) {
    listPollStartTimes.delete(query);
    return false;
  }
  if (
    !items.some(
      (item) =>
        isInProgressStatus(item.status) ||
        isReportPendingStatus(item.report_status),
    )
  ) {
    listPollStartTimes.delete(query);
    return false;
  }

  const now = Date.now();
  const startedAt = listPollStartTimes.get(query);
  if (startedAt === undefined) {
    listPollStartTimes.set(query, now);
    return LIST_POLL_INTERVAL_MS;
  }
  if (now - startedAt >= MAX_LIST_POLL_DURATION_MS) {
    return false;
  }
  return LIST_POLL_INTERVAL_MS;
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

function isIpv4Literal(host: string): boolean {
  const parts = host.split(".");
  if (parts.length !== 4) {
    return false;
  }
  return parts.every((part) => {
    if (!/^\d+$/.test(part)) {
      return false;
    }
    const num = Number(part);
    return num >= 0 && num <= 255;
  });
}

export function validateClientJdUrl(rawUrl: string): string | null {
  const trimmed = rawUrl.trim();
  if (!trimmed) {
    return "Please enter a job posting URL.";
  }
  if (trimmed.length > MAX_JD_URL_LENGTH) {
    return `Job URL must be ${MAX_JD_URL_LENGTH} characters or fewer.`;
  }

  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    return "Please enter a valid http:// or https:// job posting URL.";
  }

  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    return "Please enter a valid http:// or https:// job posting URL.";
  }

  const host = parsed.hostname.toLowerCase().replace(/\.+$/, "");
  if (
    host === "linkedin.com" ||
    host.endsWith(".linkedin.com") ||
    host === "lnkd.in" ||
    host.endsWith(".lnkd.in")
  ) {
    return LINKEDIN_URL_ERROR_MESSAGE;
  }

  if (
    !host.includes(".") ||
    host.includes(":") ||
    isIpv4Literal(host) ||
    host.endsWith(".local") ||
    host.endsWith(".internal") ||
    host.endsWith(".localhost")
  ) {
    return "Please enter a public website URL for the job posting.";
  }

  return null;
}

// ---------------------------------------------------------------------------
// Resume API
// ---------------------------------------------------------------------------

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
  formData.append("consent_accepted", "true");
  formData.append("consent_version", CONSENT_VERSION);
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

// ---------------------------------------------------------------------------
// Job Description API
// ---------------------------------------------------------------------------

export async function listJobDescriptions(
  signal?: AbortSignal,
): Promise<JobDescriptionSummary[]> {
  const { data } = await apiClient.get<JobDescriptionListResponse>(
    "/api/job-descriptions",
    { signal },
  );
  return data.items;
}

export async function getJobDescription(
  jdId: string,
  signal?: AbortSignal,
): Promise<JobDescriptionDetail> {
  const { data } = await apiClient.get<JobDescriptionDetail>(
    `/api/job-descriptions/${jdId}`,
    { signal },
  );
  return data;
}

export async function createJobDescriptionFromUrl(
  sourceUrl: string,
): Promise<JobDescriptionDetail> {
  const { data } = await apiClient.post<JobDescriptionDetail>(
    "/api/job-descriptions",
    {
      source_type: "url",
      source_url: sourceUrl.trim(),
      consent_accepted: true,
      consent_version: CONSENT_VERSION,
    },
  );
  return data;
}

export async function createJobDescriptionFromText(
  rawText: string,
): Promise<JobDescriptionDetail> {
  const { data } = await apiClient.post<JobDescriptionDetail>(
    "/api/job-descriptions",
    {
      source_type: "text",
      raw_text: rawText.trim(),
      consent_accepted: true,
      consent_version: CONSENT_VERSION,
    },
  );
  return data;
}

export async function uploadJobDescriptionPdf(
  file: File,
): Promise<JobDescriptionDetail> {
  const formData = new FormData();
  formData.append("file", file);
  formData.append("consent_accepted", "true");
  formData.append("consent_version", CONSENT_VERSION);
  const { data } = await apiClient.post<JobDescriptionDetail>(
    "/api/job-descriptions/upload",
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

export async function deleteJobDescription(jdId: string): Promise<void> {
  await apiClient.delete(`/api/job-descriptions/${jdId}`);
}

// ---------------------------------------------------------------------------
// Demo Presets API
// ---------------------------------------------------------------------------

export async function listDemoPresets(
  signal?: AbortSignal,
): Promise<DemoPresetSummary[]> {
  const { data } = await apiClient.get<DemoPresetListResponse>(
    "/api/demo/presets",
    { signal },
  );
  return data.items;
}

export async function applyDemoPreset(
  presetId: string,
): Promise<ApplyDemoPresetResponse> {
  const { data } = await apiClient.post<ApplyDemoPresetResponse>(
    `/api/demo/presets/${presetId}`,
  );
  return data;
}

// ---------------------------------------------------------------------------
// Interviews (Plan Generation & Preview) API
// ---------------------------------------------------------------------------

export async function createInterview(
  payload: CreateInterviewPayload,
): Promise<InterviewDetail> {
  const { data } = await apiClient.post<InterviewDetail>(
    "/api/interviews",
    payload,
  );
  return data;
}

export async function listInterviews(
  signal?: AbortSignal,
): Promise<InterviewSummary[]> {
  const { data } = await apiClient.get<InterviewListResponse>(
    "/api/interviews",
    { signal },
  );
  return data.items;
}

export async function getInterview(
  interviewId: string,
  signal?: AbortSignal,
): Promise<InterviewDetail> {
  const { data } = await apiClient.get<InterviewDetail>(
    `/api/interviews/${interviewId}`,
    { signal },
  );
  return data;
}

export async function deleteInterview(interviewId: string): Promise<void> {
  await apiClient.delete(`/api/interviews/${interviewId}`);
}

export async function joinInterview(
  interviewId: string,
  payload: JoinInterviewPayload = {},
): Promise<JoinInterviewResponse> {
  const { data } = await apiClient.post<JoinInterviewResponse>(
    `/api/interviews/${interviewId}/join`,
    payload,
  );
  return data;
}

export async function endInterview(
  interviewId: string,
  payload?: EndInterviewPayload,
): Promise<InterviewDetail> {
  const { data } = await apiClient.post<InterviewDetail>(
    `/api/interviews/${interviewId}/end`,
    payload,
  );
  return data;
}

export async function getInterviewReport(
  interviewId: string,
  signal?: AbortSignal,
): Promise<InterviewReportResponse> {
  const { data } = await apiClient.get<InterviewReportResponse>(
    `/api/interviews/${interviewId}/report`,
    { signal },
  );
  return data;
}

export async function retryInterviewReport(
  interviewId: string,
): Promise<InterviewReportResponse> {
  const { data } = await apiClient.post<InterviewReportResponse>(
    `/api/interviews/${interviewId}/report/retry`,
  );
  return data;
}

export async function generateInterviewDebrief(
  interviewId: string,
): Promise<InterviewReportResponse> {
  const { data } = await apiClient.post<InterviewReportResponse>(
    `/api/interviews/${interviewId}/debrief/generate`,
  );
  return data;
}

export async function retakeInterview(
  interviewId: string,
  payload?: RetakeInterviewPayload,
): Promise<InterviewDetail> {
  const { data } = await apiClient.post<InterviewDetail>(
    `/api/interviews/${interviewId}/retake`,
    payload ?? {},
  );
  return data;
}

// ---------------------------------------------------------------------------
// Cross-Session Memories API
// ---------------------------------------------------------------------------

export async function listMemories(
  status?: MemoryStatus,
  signal?: AbortSignal,
): Promise<MemoryListResponse> {
  const { data } = await apiClient.get<MemoryListResponse>("/api/memories", {
    params: status ? { status } : undefined,
    signal,
  });
  return data;
}

export async function updateMemoryStatus(
  memoryId: string,
  status: MemoryStatus,
): Promise<UserMemory> {
  const { data } = await apiClient.patch<UserMemory>(
    `/api/memories/${memoryId}`,
    { status },
  );
  return data;
}

export async function deleteMemory(memoryId: string): Promise<void> {
  await apiClient.delete(`/api/memories/${memoryId}`);
}
