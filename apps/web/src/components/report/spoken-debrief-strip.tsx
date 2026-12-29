"use client";

import { InlineSpinner } from "@/components/inline-spinner";
import {
  DEBRIEF_KEYBOARD_SEEK_STEP_SECONDS,
  formatTimestamp,
  getNextDebriefRate,
  resolveDebriefStripViewState,
} from "@/components/report/report-helpers";
import type { DebriefStatus } from "@/lib/intake-api";
import { Button } from "@heroui/react";
import { useCallback, useRef, useState, type RefObject } from "react";

export interface SpokenDebriefStripProps {
  audioRef: RefObject<HTMLAudioElement | null>;
  debriefStatus: DebriefStatus | null;
  hasDebriefAudio: boolean;
  debriefAudioUrl: string | null;
  debriefDurationSec: number | null;
  debriefErrorMessage: string | null;
  isGeneratingRequest: boolean;
  requestError: string | null;
  pollingTimedOut?: boolean;
  onGenerate: () => void;
  onCheckStatus?: () => void;
  onPlayStart?: () => void;
}

export function SpokenDebriefStrip({
  audioRef,
  debriefStatus,
  hasDebriefAudio,
  debriefAudioUrl,
  debriefDurationSec,
  debriefErrorMessage,
  isGeneratingRequest,
  requestError,
  pollingTimedOut = false,
  onGenerate,
  onCheckStatus,
  onPlayStart,
}: SpokenDebriefStripProps) {
  const isScrubbingRef = useRef(false);
  const [scrubTime, setScrubTime] = useState<number | null>(null);
  const [currentTime, setCurrentTime] = useState(0);
  const [loadedDuration, setLoadedDuration] = useState<number | null>(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [playbackRate, setPlaybackRate] = useState(1);
  const [loadError, setLoadError] = useState<string | null>(null);

  const rawDuration = loadedDuration ?? debriefDurationSec ?? 0;
  const safeDuration =
    Number.isFinite(rawDuration) && rawDuration > 0 ? rawDuration : 0;
  const effectiveTime = scrubTime ?? currentTime;
  const clampedCurrent =
    safeDuration > 0 ? Math.min(effectiveTime, safeDuration) : effectiveTime;
  const progressPct =
    safeDuration > 0
      ? Math.max(0, Math.min(100, (clampedCurrent / safeDuration) * 100))
      : 0;

  const handleTogglePlay = useCallback(() => {
    const audio = audioRef.current;
    if (!audio) {
      return;
    }
    setLoadError(null);
    if (audio.paused) {
      onPlayStart?.();
      audio.playbackRate = playbackRate;
      void audio.play().catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") {
          return;
        }
        setLoadError("Unable to start coaching debrief playback. Press Retry.");
      });
    } else {
      audio.pause();
    }
  }, [audioRef, onPlayStart, playbackRate]);

  const handleRetryAudio = useCallback(() => {
    const audio = audioRef.current;
    if (!audio) {
      return;
    }
    setLoadError(null);
    onPlayStart?.();
    audio.load();
    audio.playbackRate = playbackRate;
    void audio.play().catch((err: unknown) => {
      if (err instanceof DOMException && err.name === "AbortError") {
        return;
      }
      setLoadError("Still unable to load the coaching debrief audio.");
    });
  }, [audioRef, onPlayStart, playbackRate]);

  const handleSeek = useCallback(
    (seconds: number) => {
      const clamped = Math.max(0, seconds);
      setCurrentTime(clamped);
      if (audioRef.current) {
        audioRef.current.currentTime = clamped;
      }
    },
    [audioRef],
  );

  const commitScrub = useCallback(() => {
    if (!isScrubbingRef.current) {
      return;
    }
    isScrubbingRef.current = false;
    const target = scrubTime;
    setScrubTime(null);
    if (target !== null) {
      handleSeek(target);
    }
  }, [handleSeek, scrubTime]);

  const handleCycleRate = useCallback(() => {
    setPlaybackRate((prev) => {
      const next = getNextDebriefRate(prev);
      if (audioRef.current) {
        audioRef.current.playbackRate = next;
      }
      return next;
    });
  }, [audioRef]);

  const viewState = resolveDebriefStripViewState({
    debriefStatus,
    hasDebriefAudio,
    debriefAudioUrl,
    isGeneratingRequest,
    requestError,
    pollingTimedOut,
  });
  const isReady = viewState === "ready";
  const errorMessage = requestError ?? debriefErrorMessage;

  return (
    <section
      aria-labelledby="spoken-debrief-heading"
      className="border-l-2 border-accent pl-4"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div className="flex items-center gap-2">
          <h3
            id="spoken-debrief-heading"
            className="text-xs font-medium uppercase tracking-wider text-foreground"
          >
            Spoken coaching debrief
          </h3>
          <span className="text-xs text-muted">· Sanchita</span>
        </div>
        {isReady && safeDuration > 0 ? (
          <span className="font-mono text-xs tabular-nums text-muted">
            {formatTimestamp(safeDuration)}
          </span>
        ) : null}
      </div>

      {viewState === "ready" && debriefAudioUrl ? (
        <div className="mt-3 space-y-2.5">
          <audio
            ref={audioRef}
            src={debriefAudioUrl}
            preload="metadata"
            onTimeUpdate={(e) => {
              if (!isScrubbingRef.current) {
                setCurrentTime(e.currentTarget.currentTime);
              }
            }}
            onLoadedMetadata={(e) => {
              setLoadError(null);
              e.currentTarget.playbackRate = playbackRate;
              const d = e.currentTarget.duration;
              if (Number.isFinite(d) && d > 0) {
                setLoadedDuration(d);
              }
            }}
            onPlay={(e) => {
              setLoadError(null);
              e.currentTarget.playbackRate = playbackRate;
              onPlayStart?.();
              setIsPlaying(true);
            }}
            onPause={() => setIsPlaying(false)}
            onEnded={() => setIsPlaying(false)}
            onError={() =>
              setLoadError(
                "Unable to load the spoken debrief audio. Press Retry.",
              )
            }
          />

          {loadError ? (
            <div
              role="alert"
              className="flex flex-wrap items-center justify-between gap-2 text-xs text-danger"
            >
              <span>{loadError}</span>
              <button
                type="button"
                onClick={handleRetryAudio}
                className="keyboard-focus pressable inline-flex h-6 items-center rounded border border-danger/30 bg-background px-2 text-xs font-medium text-danger transition-colors hover:bg-danger/10"
              >
                Retry
              </button>
            </div>
          ) : null}

          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={handleTogglePlay}
              aria-label={
                isPlaying
                  ? "Pause spoken coaching debrief"
                  : "Play spoken coaching debrief"
              }
              className="keyboard-focus pressable inline-flex size-9 shrink-0 items-center justify-center rounded-full bg-accent text-accent-foreground transition-opacity hover:opacity-90"
            >
              {isPlaying ? (
                <svg
                  aria-hidden="true"
                  viewBox="0 0 16 16"
                  fill="currentColor"
                  className="size-3.5"
                >
                  <rect x="3.5" y="2.75" width="3" height="10.5" rx="0.75" />
                  <rect x="9.5" y="2.75" width="3" height="10.5" rx="0.75" />
                </svg>
              ) : (
                <svg
                  aria-hidden="true"
                  viewBox="0 0 16 16"
                  fill="currentColor"
                  className="ml-0.5 size-3.5"
                >
                  <path d="M4 2.75v10.5l9-5.25-9-5.25Z" />
                </svg>
              )}
            </button>

            <span className="shrink-0 font-mono text-xs tabular-nums text-muted">
              {formatTimestamp(clampedCurrent)}
            </span>

            <div className="group relative flex h-6 flex-1 items-center">
              <div
                aria-hidden="true"
                className="relative h-1.5 w-full overflow-hidden rounded-full bg-surface-tertiary"
              >
                <div
                  className="h-full rounded-full bg-accent transition-[width] duration-75"
                  style={{ width: `${progressPct}%` }}
                />
              </div>

              <span
                aria-hidden="true"
                style={{ left: `${progressPct}%` }}
                className="pointer-events-none absolute size-3 -translate-x-1/2 rounded-full bg-accent shadow-sm transition-transform group-hover:scale-125 group-focus-within:scale-125 group-focus-within:ring-2 group-focus-within:ring-focus group-focus-within:ring-offset-2"
              />

              <input
                type="range"
                min={0}
                max={safeDuration || 1}
                step={DEBRIEF_KEYBOARD_SEEK_STEP_SECONDS}
                value={safeDuration > 0 ? clampedCurrent : 0}
                disabled={safeDuration <= 0}
                aria-label="Seek spoken coaching debrief"
                aria-valuetext={`${formatTimestamp(clampedCurrent)} of ${formatTimestamp(safeDuration)}`}
                onPointerDown={() => {
                  isScrubbingRef.current = true;
                }}
                onTouchStart={() => {
                  isScrubbingRef.current = true;
                }}
                onPointerUp={commitScrub}
                onPointerCancel={commitScrub}
                onTouchEnd={commitScrub}
                onTouchCancel={commitScrub}
                onBlur={commitScrub}
                onChange={(e) => {
                  const next = Number(e.target.value);
                  if (isScrubbingRef.current) {
                    setScrubTime(next);
                  } else {
                    handleSeek(next);
                  }
                }}
                className="absolute inset-0 h-full w-full cursor-pointer opacity-0 disabled:cursor-not-allowed"
              />
            </div>

            <button
              type="button"
              onClick={handleCycleRate}
              aria-label={`Coaching debrief playback speed ${playbackRate}x`}
              className="keyboard-focus pressable inline-flex h-7 min-w-[2.75rem] shrink-0 items-center justify-center rounded-md border border-border bg-background px-2 font-mono text-xs font-medium tabular-nums text-foreground transition-colors hover:bg-surface-secondary"
            >
              {playbackRate}×
            </button>
          </div>
        </div>
      ) : viewState === "pending_timeout" ? (
        <div
          role="status"
          aria-live="polite"
          className="mt-2.5 flex flex-wrap items-center justify-between gap-3"
        >
          <p className="max-w-[54ch] text-sm text-muted">
            Still recording your spoken coaching debrief. It may be taking
            longer than usual.
          </p>
          {onCheckStatus ? (
            <Button size="sm" variant="secondary" onPress={onCheckStatus}>
              Check status
            </Button>
          ) : null}
        </div>
      ) : viewState === "pending" ? (
        <div
          role="status"
          aria-live="polite"
          className="mt-2.5 flex items-center gap-2.5 text-sm text-muted"
        >
          <InlineSpinner />
          <span>
            Sanchita is recording your spoken coaching debrief… usually takes
            under 10 seconds.
          </span>
        </div>
      ) : viewState === "failed" ? (
        <div className="mt-2.5 flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm text-danger">
            {errorMessage ??
              "Could not generate the spoken coaching debrief."}
          </p>
          <Button
            size="sm"
            variant="secondary"
            onPress={onGenerate}
            isDisabled={isGeneratingRequest}
          >
            Retry debrief
          </Button>
        </div>
      ) : (
        <div className="mt-2.5 flex flex-wrap items-center justify-between gap-3">
          <p className="max-w-[54ch] text-sm text-muted">
            Hear Sanchita walk through your score, biggest gap, and top fix for
            your next round in under a minute.
          </p>
          <Button
            size="sm"
            variant="secondary"
            onPress={onGenerate}
            isDisabled={isGeneratingRequest}
          >
            Generate audio debrief
          </Button>
        </div>
      )}
    </section>
  );
}
