"use client";

import { InlineSpinner } from "@/components/inline-spinner";
import { StandardPageShell } from "@/components/interview-room/room-status-views";
import {
  getNextPlaybackRate,
  ReportAudioPlayer,
} from "@/components/report/report-audio-player";
import {
  DEBRIEF_MAX_POLL_MS,
  findActiveTurnIndex,
} from "@/components/report/report-helpers";
import {
  ReportFailedView,
  ReportProcessingView,
  ReportTooShortView,
} from "@/components/report/report-state-views";
import { ReportSummarySection } from "@/components/report/report-summary-section";
import { TopicEvaluationCard } from "@/components/report/topic-evaluation-card";
import {
  type HighlightTurnRequest,
  TranscriptPanel,
} from "@/components/report/transcript-panel";
import { getApiErrorCode, getApiErrorMessage } from "@/lib/api-client";
import {
  generateInterviewDebrief,
  getInterviewReport,
  intakeQueryKeys,
  type InterviewReportResponse,
  isDebriefPendingStatus,
  isReportPendingStatus,
  retakeInterview,
  retryInterviewReport,
  type TranscriptTurn,
} from "@/lib/intake-api";
import { Alert, Button, Skeleton } from "@heroui/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import axios from "axios";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

const REPORT_POLL_INTERVAL_MS = 2_000;
const REPORT_MAX_POLL_MS = 3 * 60 * 1000;

function isNonRetryableReportError(error: unknown): boolean {
  if (!axios.isAxiosError(error)) {
    return false;
  }
  const status = error.response?.status;
  return status === 401 || status === 403 || status === 404 || status === 409;
}

function isAbortError(error: unknown): boolean {
  if (error instanceof DOMException && error.name === "AbortError") {
    return true;
  }
  return (
    typeof error === "object" &&
    error !== null &&
    "name" in error &&
    (error as { name?: unknown }).name === "AbortError"
  );
}

export interface InterviewReportClientProps {
  interviewId: string;
  userEmail: string;
  userName: string;
}

export function InterviewReportClient({
  interviewId,
  userEmail,
  userName,
}: InterviewReportClientProps) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const debriefAudioRef = useRef<HTMLAudioElement | null>(null);
  const pollStartRef = useRef<number | null>(null);
  const debriefPollStartRef = useRef<number | null>(null);

  const [pollingTimedOut, setPollingTimedOut] = useState(false);
  const [pollEpoch, setPollEpoch] = useState(0);
  const [debriefPollingTimedOut, setDebriefPollingTimedOut] = useState(false);
  const [debriefPollEpoch, setDebriefPollEpoch] = useState(0);
  const [currentTime, setCurrentTime] = useState(0);
  const [audioDuration, setAudioDuration] = useState<number | null>(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [playbackRate, setPlaybackRate] = useState(1);
  const [audioLoadError, setAudioLoadError] = useState<string | null>(null);
  const [highlightRequest, setHighlightRequest] =
    useState<HighlightTurnRequest | null>(null);
  const [retryError, setRetryError] = useState<string | null>(null);
  const [retakeError, setRetakeError] = useState<string | null>(null);
  const [debriefRequestError, setDebriefRequestError] = useState<string | null>(
    null,
  );

  const reportQuery = useQuery<InterviewReportResponse>({
    queryKey: intakeQueryKeys.interviewReport(interviewId),
    queryFn: ({ signal }) => getInterviewReport(interviewId, signal),
    enabled: Boolean(interviewId),
    staleTime: 0,
    retry: (failureCount, error) => {
      if (isNonRetryableReportError(error)) {
        return false;
      }
      return failureCount < 1;
    },
    refetchInterval: (q) => {
      if (q.state.error && isNonRetryableReportError(q.state.error)) {
        return false;
      }
      const status = q.state.data?.report_status;
      if (isReportPendingStatus(status)) {
        const now = Date.now();
        if (pollStartRef.current === null) {
          pollStartRef.current = now;
        }
        if (now - pollStartRef.current >= REPORT_MAX_POLL_MS) {
          return false;
        }
        return REPORT_POLL_INTERVAL_MS;
      }
      const debriefStatus = q.state.data?.debrief_status;
      if (status === "ready" && isDebriefPendingStatus(debriefStatus)) {
        const now = Date.now();
        if (debriefPollStartRef.current === null) {
          debriefPollStartRef.current = now;
        }
        if (now - debriefPollStartRef.current >= DEBRIEF_MAX_POLL_MS) {
          return false;
        }
        return REPORT_POLL_INTERVAL_MS;
      }
      debriefPollStartRef.current = null;
      return false;
    },
  });

  const data = reportQuery.data;
  const reportStatus = data?.report_status;
  const isPendingReport = isReportPendingStatus(reportStatus);
  const isPendingDebrief =
    reportStatus === "ready" && isDebriefPendingStatus(data?.debrief_status);

  useEffect(() => {
    if (!isPendingReport) {
      pollStartRef.current = null;
      return;
    }
    if (pollStartRef.current === null) {
      pollStartRef.current = Date.now();
    }
    const elapsed = Date.now() - pollStartRef.current;
    const remaining = Math.max(0, REPORT_MAX_POLL_MS - elapsed);
    const timer = window.setTimeout(() => {
      setPollingTimedOut(true);
    }, remaining);
    return () => window.clearTimeout(timer);
  }, [isPendingReport, pollEpoch]);

  useEffect(() => {
    if (!isPendingDebrief) {
      debriefPollStartRef.current = null;
      return;
    }
    if (debriefPollStartRef.current === null) {
      debriefPollStartRef.current = Date.now();
    }
    const elapsed = Date.now() - debriefPollStartRef.current;
    const remaining = Math.max(0, DEBRIEF_MAX_POLL_MS - elapsed);
    const timer = window.setTimeout(() => {
      setDebriefPollingTimedOut(true);
    }, remaining);
    return () => window.clearTimeout(timer);
  }, [isPendingDebrief, debriefPollEpoch]);

  // Refresh dashboard list and memories once report transitions out of pending/generating.
  const prevStatusRef = useRef<string | undefined>(undefined);
  useEffect(() => {
    if (
      isReportPendingStatus(prevStatusRef.current) &&
      reportStatus &&
      !isReportPendingStatus(reportStatus)
    ) {
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.interviews(),
      });
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.memories(),
      });
    }
    prevStatusRef.current = reportStatus;
  }, [queryClient, reportStatus]);

  const retakeMutation = useMutation({
    mutationFn: () => retakeInterview(interviewId),
    onSuccess: (created) => {
      setRetakeError(null);
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.interviews(),
      });
      router.push(`/interviews/${created.id}`);
    },
    onError: (err) => {
      setRetakeError(getApiErrorMessage(err));
    },
  });

  const retryMutation = useMutation({
    mutationFn: () => retryInterviewReport(interviewId),
    onSuccess: (updated) => {
      setRetryError(null);
      setDebriefRequestError(null);
      setPollingTimedOut(false);
      setDebriefPollingTimedOut(false);
      pollStartRef.current = Date.now();
      debriefPollStartRef.current = null;
      setPollEpoch((e) => e + 1);
      setDebriefPollEpoch((e) => e + 1);
      queryClient.setQueryData(
        intakeQueryKeys.interviewReport(interviewId),
        updated,
      );
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.interviews(),
      });
    },
    onError: (err) => {
      setRetryError(getApiErrorMessage(err));
    },
  });

  const debriefMutation = useMutation({
    mutationFn: () => generateInterviewDebrief(interviewId),
    onSuccess: (updated) => {
      setDebriefRequestError(null);
      setDebriefPollingTimedOut(false);
      debriefPollStartRef.current = Date.now();
      setDebriefPollEpoch((e) => e + 1);
      queryClient.setQueryData(
        intakeQueryKeys.interviewReport(interviewId),
        updated,
      );
    },
    onError: (err) => {
      setDebriefRequestError(getApiErrorMessage(err));
    },
  });

  const handleDebriefPlayStart = useCallback(() => {
    const recording = audioRef.current;
    if (recording && !recording.paused) {
      recording.pause();
    }
  }, []);

  const pauseDebriefAudio = useCallback(() => {
    const debrief = debriefAudioRef.current;
    if (debrief && !debrief.paused) {
      debrief.pause();
    }
  }, []);

  const handleCheckStatus = useCallback(() => {
    setPollingTimedOut(false);
    pollStartRef.current = Date.now();
    setPollEpoch((e) => e + 1);
    void reportQuery.refetch();
  }, [reportQuery]);

  const handleCheckDebriefStatus = useCallback(() => {
    setDebriefPollingTimedOut(false);
    debriefPollStartRef.current = Date.now();
    setDebriefPollEpoch((e) => e + 1);
    void reportQuery.refetch();
  }, [reportQuery]);

  const handleRecordingPlayStateChange = useCallback(
    (playing: boolean) => {
      setIsPlaying(playing);
      if (playing) {
        pauseDebriefAudio();
      }
    },
    [pauseDebriefAudio],
  );

  const seekTo = useCallback(
    (seconds: number, autoPlay: boolean) => {
      const clamped = Math.max(0, seconds);
      setCurrentTime(clamped);
      const audio = audioRef.current;
      if (!audio) {
        return;
      }
      setAudioLoadError(null);
      audio.currentTime = clamped;
      if (autoPlay) {
        pauseDebriefAudio();
        void audio.play().catch(() => {
          // Browser autoplay policies can reject if not directly triggered.
        });
      }
    },
    [pauseDebriefAudio],
  );

  const handleTogglePlay = useCallback(() => {
    const audio = audioRef.current;
    if (!audio) {
      return;
    }
    setAudioLoadError(null);
    if (audio.paused) {
      pauseDebriefAudio();
      void audio.play().catch((err: unknown) => {
        if (isAbortError(err)) {
          return;
        }
        setAudioLoadError("Unable to start playback. Press Retry or play again.");
      });
    } else {
      audio.pause();
    }
  }, [pauseDebriefAudio]);

  const handleRetryAudio = useCallback(() => {
    const audio = audioRef.current;
    if (!audio) {
      return;
    }
    setAudioLoadError(null);
    pauseDebriefAudio();
    audio.load();
    audio.playbackRate = playbackRate;
    void audio.play().catch((err: unknown) => {
      if (isAbortError(err)) {
        return;
      }
      setAudioLoadError("Still unable to load the audio recording. Try again shortly.");
    });
  }, [pauseDebriefAudio, playbackRate]);

  const handleCyclePlaybackRate = useCallback(() => {
    setPlaybackRate((prev) => {
      const next = getNextPlaybackRate(prev);
      if (audioRef.current) {
        audioRef.current.playbackRate = next;
      }
      return next;
    });
  }, []);

  const handleSeekToMoment = useCallback(
    (offsetSec: number, turnIndex: number) => {
      setHighlightRequest((prev) => ({
        turnIndex,
        seq: (prev?.seq ?? 0) + 1,
      }));
      if (data?.has_audio) {
        seekTo(offsetSec, true);
      }
    },
    [data?.has_audio, seekTo],
  );

  const handleSelectTurn = useCallback(
    (turn: TranscriptTurn) => {
      setHighlightRequest((prev) => ({
        turnIndex: turn.turn_index,
        seq: (prev?.seq ?? 0) + 1,
      }));
      if (data?.has_audio && turn.start_offset_sec !== null) {
        seekTo(turn.start_offset_sec, true);
      }
    },
    [data?.has_audio, seekTo],
  );

  const turns = useMemo(() => data?.turns ?? [], [data?.turns]);
  const activeTurnIndex = useMemo(() => {
    if (!data?.has_audio || (!isPlaying && currentTime === 0)) {
      return null;
    }
    return findActiveTurnIndex(turns, currentTime);
  }, [data?.has_audio, isPlaying, currentTime, turns]);

  const topicTitles = useMemo<Record<string, string>>(() => {
    const map: Record<string, string> = {};
    if (!data) {
      return map;
    }
    for (const topic of data.report?.topics ?? []) {
      if (topic.topic_id && topic.title) {
        map[topic.topic_id] = topic.title;
      }
    }
    for (const event of data.events) {
      if (event.topic_id && event.summary && !map[event.topic_id]) {
        map[event.topic_id] = event.summary;
      }
    }
    return map;
  }, [data]);

  const activeTopicLabel = useMemo(() => {
    if (activeTurnIndex === null) {
      return null;
    }
    const turn = turns.find((t) => t.turn_index === activeTurnIndex);
    if (!turn?.topic_id) {
      return null;
    }
    return topicTitles[turn.topic_id] ?? null;
  }, [activeTurnIndex, topicTitles, turns]);

  if (reportQuery.isPending && !data) {
    return (
      <StandardPageShell userEmail={userEmail} userName={userName}>
        <div
          className="space-y-6"
          role="status"
          aria-busy="true"
          aria-label="Loading interview report"
        >
          <div className="space-y-2 border-b border-separator pb-6">
            <Skeleton className="h-4 w-32 rounded-md" />
            <Skeleton className="h-7 w-72 rounded-md" />
            <Skeleton className="h-4 w-48 rounded-md" />
          </div>
          <div className="grid grid-cols-1 gap-8 lg:grid-cols-12 lg:gap-10">
            <div className="space-y-6 lg:col-span-7">
              <Skeleton className="h-32 w-full rounded-md" />
              <Skeleton className="h-24 w-full rounded-md" />
              <Skeleton className="h-44 w-full rounded-md" />
            </div>
            <div className="lg:col-span-5 lg:border-l lg:border-separator lg:pl-8">
              <Skeleton className="h-96 w-full rounded-md" />
            </div>
          </div>
        </div>
      </StandardPageShell>
    );
  }

  if (reportQuery.isError && !data) {
    const errorCode = getApiErrorCode(reportQuery.error);
    const isNotCompleted = errorCode === "INTERVIEW_NOT_COMPLETED";

    return (
      <StandardPageShell userEmail={userEmail} userName={userName}>
        <div className="max-w-xl space-y-4">
          <Alert status={isNotCompleted ? "warning" : "danger"} role="alert">
            <Alert.Indicator />
            <Alert.Content>
              <Alert.Title>
                {isNotCompleted
                  ? "This interview hasn’t finished yet"
                  : "Could not load interview report"}
              </Alert.Title>
              <Alert.Description>
                {getApiErrorMessage(reportQuery.error)}
              </Alert.Description>
            </Alert.Content>
          </Alert>
          <div className="flex flex-wrap items-center gap-4">
            {isNotCompleted ? (
              <Link
                href={`/interviews/${interviewId}`}
                className="keyboard-focus pressable inline-flex h-9 items-center justify-center rounded-lg bg-accent px-4 text-sm font-medium text-accent-foreground hover:opacity-90"
              >
                Return to interview room
              </Link>
            ) : (
              <Button
                size="sm"
                variant="secondary"
                onPress={() => void reportQuery.refetch()}
              >
                Try again
              </Button>
            )}
            <Link
              href="/dashboard"
              className="keyboard-focus text-link rounded-sm text-sm font-medium text-muted hover:text-foreground"
            >
              Back to dashboard
            </Link>
          </div>
        </div>
      </StandardPageShell>
    );
  }

  if (!data) {
    return null;
  }

  const effectiveDuration = audioDuration ?? data.duration_sec ?? 0;
  const sameOriginAudioUrl = data.has_audio
    ? `/api/interviews/${interviewId}/audio`
    : null;
  const sameOriginDebriefAudioUrl = data.has_debrief_audio
    ? `/api/interviews/${interviewId}/debrief/audio`
    : null;

  return (
    <StandardPageShell userEmail={userEmail} userName={userName}>
      <div className="flex flex-1 flex-col">
        {/* Page header — matches PreCallLobby's flat editorial rhythm */}
        <header className="space-y-2 border-b border-separator pb-6">
          <Link
            href="/dashboard"
            className="keyboard-focus -ml-1 inline-flex min-h-9 items-center gap-1 rounded-md px-1 text-sm text-muted transition-colors hover:text-foreground"
          >
            <svg
              aria-hidden="true"
              viewBox="0 0 16 16"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.75"
              className="size-4"
            >
              <path
                d="M10 3.5L5.5 8L10 12.5"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
            Back to dashboard
          </Link>

          <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
            <div className="min-w-0">
              <div className="flex flex-wrap items-baseline gap-2.5">
                <h1 className="type-heading font-[var(--font-special-gothic)] text-2xl text-foreground sm:text-[1.75rem]">
                  {data.role_title}
                </h1>
                {data.round_number > 1 ? (
                  <span className="inline-flex items-center rounded bg-from-memory px-2 py-0.5 font-mono text-[11px] font-medium text-from-memory-ink">
                    Round {data.round_number}
                  </span>
                ) : null}
              </div>
              <p className="mt-1 text-sm text-muted">
                {[
                  data.company_name,
                  `${data.target_duration_min}-minute mock interview`,
                ]
                  .filter(Boolean)
                  .join(" · ")}
                {data.parent_interview_id ? (
                  <>
                    {" · "}
                    <Link
                      href={`/interviews/${data.parent_interview_id}/report`}
                      className="keyboard-focus text-link rounded-sm text-muted hover:text-foreground"
                    >
                      Compare Round {data.parent_round_number ?? 1}
                    </Link>
                  </>
                ) : null}
              </p>
            </div>

            <div className="flex shrink-0 flex-wrap items-center gap-2.5">
              {data.can_retake ? (
                <Button
                  variant="primary"
                  size="sm"
                  className="h-9 px-3.5 font-medium"
                  isPending={retakeMutation.isPending}
                  isDisabled={retakeMutation.isPending}
                  onPress={() => retakeMutation.mutate()}
                >
                  {({ isPending }) => (
                    <>
                      {isPending ? <InlineSpinner /> : null}
                      {isPending
                        ? `Preparing Round ${data.round_number + 1}…`
                        : `Retake (Round ${data.round_number + 1})`}
                    </>
                  )}
                </Button>
              ) : null}
              <Link
                href="/interviews/new/resume"
                className="keyboard-focus inline-flex h-9 items-center justify-center rounded-lg border border-border bg-background px-3.5 text-sm font-medium text-foreground transition-colors hover:bg-surface-secondary"
              >
                New interview
              </Link>
            </div>
          </div>
        </header>

        {retakeError ? (
          <div className="mt-5">
            <Alert status="danger" role="alert">
              <Alert.Indicator />
              <Alert.Content>
                <Alert.Title>Could not start retake round</Alert.Title>
                <Alert.Description>{retakeError}</Alert.Description>
              </Alert.Content>
            </Alert>
          </div>
        ) : null}

        {retryError ? (
          <div className="mt-5">
            <Alert status="danger" role="alert">
              <Alert.Indicator />
              <Alert.Content>
                <Alert.Title>Could not retry evaluation</Alert.Title>
                <Alert.Description>{retryError}</Alert.Description>
              </Alert.Content>
            </Alert>
          </div>
        ) : null}

        {/* Main 2-column content: Editorial Dossier (left) + Studio Transcript Rail (right) */}
        <div className="animate-uncover mt-7 grid flex-1 grid-cols-1 items-start gap-8 lg:grid-cols-12 lg:gap-10">
          <div className="space-y-10 lg:col-span-7">
            {isPendingReport ? (
              <ReportProcessingView
                status={data.report_status}
                pollingTimedOut={pollingTimedOut}
                onCheckStatus={handleCheckStatus}
              />
            ) : data.report_status === "too_short" ? (
              <ReportTooShortView reason={data.too_short_reason} />
            ) : data.report_status === "failed" ? (
              <ReportFailedView
                errorMessage={data.error_message}
                canRetry={data.can_retry ?? false}
                isRetrying={retryMutation.isPending}
                onRetry={() => retryMutation.mutate()}
              />
            ) : data.report ? (
              <>
                <ReportSummarySection
                  report={data.report}
                  durationSec={data.duration_sec}
                  targetDurationMin={data.target_duration_min}
                  parentScore={data.parent_score}
                  parentRoundNumber={data.parent_round_number}
                  debriefAudioRef={debriefAudioRef}
                  debriefStatus={data.debrief_status ?? null}
                  hasDebriefAudio={Boolean(data.has_debrief_audio)}
                  debriefAudioUrl={sameOriginDebriefAudioUrl}
                  debriefDurationSec={data.debrief_duration_sec ?? null}
                  debriefErrorMessage={data.debrief_error_message ?? null}
                  isGeneratingDebrief={debriefMutation.isPending}
                  debriefRequestError={debriefRequestError}
                  debriefPollingTimedOut={debriefPollingTimedOut}
                  onGenerateDebrief={() => debriefMutation.mutate()}
                  onCheckDebriefStatus={handleCheckDebriefStatus}
                  onDebriefPlayStart={handleDebriefPlayStart}
                />

                <section
                  aria-labelledby="topic-breakdown-heading"
                  className="space-y-4 pt-2"
                >
                  <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-separator pb-3">
                    <h2
                      id="topic-breakdown-heading"
                      className="text-xs font-medium uppercase tracking-wider text-muted"
                    >
                      Topic-by-topic breakdown
                    </h2>
                    <span className="text-xs text-muted">
                      Click any timestamp to jump the recording
                    </span>
                  </div>

                  <div className="divide-y divide-separator">
                    {data.report.topics.map((topic, index) => (
                      <TopicEvaluationCard
                        key={topic.topic_id}
                        topic={topic}
                        index={index}
                        hasAudio={data.has_audio}
                        onSeekToMoment={handleSeekToMoment}
                      />
                    ))}
                  </div>
                </section>
              </>
            ) : (
              <ReportFailedView
                errorMessage="Report data was unavailable. Please retry evaluation."
                canRetry={data.can_retry ?? false}
                isRetrying={retryMutation.isPending}
                onRetry={() => retryMutation.mutate()}
              />
            )}
          </div>

          <aside className="lg:sticky lg:top-20 lg:col-span-5">
            <TranscriptPanel
              turns={turns}
              events={data.events}
              topicTitles={topicTitles}
              activeTurnIndex={activeTurnIndex}
              highlightRequest={highlightRequest}
              hasAudio={data.has_audio}
              isPlaying={isPlaying}
              isPendingReport={isPendingReport}
              onSelectTurn={handleSelectTurn}
            />
          </aside>
        </div>

        {/* Sticky bottom HTML5 audio player */}
        {sameOriginAudioUrl ? (
          <ReportAudioPlayer
            audioRef={audioRef}
            audioUrl={sameOriginAudioUrl}
            currentTime={currentTime}
            duration={effectiveDuration}
            isPlaying={isPlaying}
            playbackRate={playbackRate}
            loadError={audioLoadError}
            events={data.events}
            topicTitles={topicTitles}
            activeTopicLabel={activeTopicLabel}
            onTogglePlay={handleTogglePlay}
            onRetryAudio={handleRetryAudio}
            onSeek={(sec) => seekTo(sec, false)}
            onCyclePlaybackRate={handleCyclePlaybackRate}
            onTimeUpdate={setCurrentTime}
            onLoadedMetadata={(d) => setAudioDuration(d)}
            onPlayStateChange={handleRecordingPlayStateChange}
            onError={setAudioLoadError}
          />
        ) : null}
      </div>
    </StandardPageShell>
  );
}
