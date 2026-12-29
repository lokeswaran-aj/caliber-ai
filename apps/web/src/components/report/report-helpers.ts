import type {
  DebriefStatus,
  ReportVerdict,
  RubricScores,
  TopicCategory,
  TranscriptTurn,
} from "@/lib/intake-api";

export function formatTimestamp(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds)) {
    return "00:00";
  }
  const clamped = Math.max(0, Math.floor(seconds));
  const hours = Math.floor(clamped / 3600);
  const mins = Math.floor((clamped % 3600) / 60);
  const secs = clamped % 60;
  const pad = (n: number) => String(n).padStart(2, "0");
  if (hours > 0) {
    return `${hours}:${pad(mins)}:${pad(secs)}`;
  }
  return `${pad(mins)}:${pad(secs)}`;
}

export function formatDurationLabel(
  seconds: number | null | undefined,
): string | null {
  if (seconds === null || seconds === undefined || !Number.isFinite(seconds)) {
    return null;
  }
  const totalSec = Math.max(0, Math.round(seconds));
  if (totalSec < 60) {
    return `${totalSec}s`;
  }
  const mins = Math.floor(totalSec / 60);
  const secs = totalSec % 60;
  return secs > 0 ? `${mins}m ${secs}s` : `${mins}m`;
}

/**
 * Find the transcript turn active at `currentTimeSec` during audio playback.
 * Prefers a turn whose `[start_offset_sec, end_offset_sec]` window contains the
 * playhead, falling back to the latest started turn within 8 seconds.
 */
export function findActiveTurnIndex(
  turns: readonly Pick<
    TranscriptTurn,
    "turn_index" | "start_offset_sec" | "end_offset_sec"
  >[],
  currentTimeSec: number,
): number | null {
  if (!Number.isFinite(currentTimeSec) || currentTimeSec < 0 || turns.length === 0) {
    return null;
  }

  let latestStarted: { turnIndex: number; start: number; end: number | null } | null =
    null;

  for (const turn of turns) {
    const start = turn.start_offset_sec;
    if (start === null || start === undefined || !Number.isFinite(start)) {
      continue;
    }
    const end =
      turn.end_offset_sec !== null &&
      turn.end_offset_sec !== undefined &&
      Number.isFinite(turn.end_offset_sec)
        ? turn.end_offset_sec
        : null;

    if (end !== null && currentTimeSec >= start && currentTimeSec <= end) {
      return turn.turn_index;
    }
    if (start <= currentTimeSec) {
      if (latestStarted === null || start >= latestStarted.start) {
        latestStarted = { turnIndex: turn.turn_index, start, end };
      }
    }
  }

  if (latestStarted === null) {
    return null;
  }
  const referenceEnd = latestStarted.end ?? latestStarted.start;
  if (currentTimeSec - referenceEnd <= 8) {
    return latestStarted.turnIndex;
  }
  return null;
}

export interface VerdictMeta {
  label: string;
  chipColor: "success" | "warning" | "danger" | "default";
}

export function getVerdictMeta(
  verdict: ReportVerdict | null | undefined,
): VerdictMeta {
  switch (verdict) {
    case "strong_hire":
      return { label: "Strong hire", chipColor: "success" };
    case "hire":
      return { label: "Hire", chipColor: "success" };
    case "lean_hire":
      return { label: "Lean hire", chipColor: "warning" };
    case "lean_no_hire":
      return { label: "Lean no hire", chipColor: "warning" };
    case "no_hire":
      return { label: "No hire", chipColor: "danger" };
    default:
      return { label: "Pending", chipColor: "default" };
  }
}

export interface TopicCategoryMeta {
  label: string;
  badgeClassName: string;
  stripeClassName: string;
}

export function getTopicCategoryMeta(
  category: TopicCategory | string,
): TopicCategoryMeta {
  switch (category) {
    case "resume_deep_dive":
      return {
        label: "From resume",
        badgeClassName: "bg-from-resume text-from-resume-ink",
        stripeClassName: "border-from-resume",
      };
    case "memory_probe":
      return {
        label: "From memory",
        badgeClassName: "bg-from-memory text-from-memory-ink",
        stripeClassName: "border-from-memory",
      };
    default:
      return {
        label: "From role",
        badgeClassName: "bg-from-role text-from-role-ink",
        stripeClassName: "border-from-role",
      };
  }
}

export interface RubricRowItem {
  key: keyof RubricScores;
  label: string;
  score: number;
}

export function getRubricItems(rubric: RubricScores): RubricRowItem[] {
  const items: RubricRowItem[] = [
    { key: "technical_depth", label: "Technical depth", score: rubric.technical_depth },
    { key: "problem_solving", label: "Problem solving", score: rubric.problem_solving },
    { key: "communication", label: "Communication", score: rubric.communication },
  ];
  if (rubric.system_design !== null && rubric.system_design !== undefined) {
    items.push({
      key: "system_design",
      label: "System design",
      score: rubric.system_design,
    });
  }
  return items;
}

export const DEBRIEF_PLAYBACK_RATES = [1, 1.25, 1.5] as const;
export const DEBRIEF_KEYBOARD_SEEK_STEP_SECONDS = 5;
export const DEBRIEF_MAX_POLL_MS = 6 * 60 * 1000;

export function getNextDebriefRate(current: number): number {
  const idx = DEBRIEF_PLAYBACK_RATES.indexOf(
    current as (typeof DEBRIEF_PLAYBACK_RATES)[number],
  );
  if (idx === -1 || idx === DEBRIEF_PLAYBACK_RATES.length - 1) {
    return DEBRIEF_PLAYBACK_RATES[0];
  }
  return DEBRIEF_PLAYBACK_RATES[idx + 1];
}

export type DebriefStripViewState =
  | "ready"
  | "pending"
  | "pending_timeout"
  | "failed"
  | "idle";

export function resolveDebriefStripViewState(input: {
  debriefStatus: DebriefStatus | null;
  hasDebriefAudio: boolean;
  debriefAudioUrl: string | null;
  isGeneratingRequest: boolean;
  requestError: string | null;
  pollingTimedOut: boolean;
}): DebriefStripViewState {
  if (
    input.debriefStatus === "ready" &&
    input.hasDebriefAudio &&
    Boolean(input.debriefAudioUrl)
  ) {
    return "ready";
  }
  const isPending =
    input.debriefStatus === "pending" ||
    input.debriefStatus === "generating" ||
    input.isGeneratingRequest;
  if (isPending) {
    return input.pollingTimedOut && !input.isGeneratingRequest
      ? "pending_timeout"
      : "pending";
  }
  if (input.debriefStatus === "failed" || Boolean(input.requestError)) {
    return "failed";
  }
  return "idle";
}
