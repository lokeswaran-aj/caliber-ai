"use client";

import { APP_CONTAINER } from "@/components/app-shell";
import { formatTimestamp } from "@/components/report/report-helpers";
import type { InterviewEvent } from "@/lib/intake-api";
import { useRef, useState, type RefObject } from "react";

const PLAYBACK_RATES = [1, 1.25, 1.5, 2] as const;
export const KEYBOARD_SEEK_STEP_SECONDS = 5;

export interface ReportAudioPlayerProps {
  audioRef: RefObject<HTMLAudioElement | null>;
  audioUrl: string;
  currentTime: number;
  duration: number;
  isPlaying: boolean;
  playbackRate: number;
  loadError: string | null;
  events: readonly InterviewEvent[];
  topicTitles?: Readonly<Record<string, string>>;
  activeTopicLabel?: string | null;
  onTogglePlay: () => void;
  onRetryAudio: () => void;
  onSeek: (seconds: number) => void;
  onCyclePlaybackRate: () => void;
  onTimeUpdate: (seconds: number) => void;
  onLoadedMetadata: (durationSec: number) => void;
  onPlayStateChange: (playing: boolean) => void;
  onError: (message: string | null) => void;
}

export function ReportAudioPlayer({
  audioRef,
  audioUrl,
  currentTime,
  duration,
  isPlaying,
  playbackRate,
  loadError,
  events,
  topicTitles,
  activeTopicLabel,
  onTogglePlay,
  onRetryAudio,
  onSeek,
  onCyclePlaybackRate,
  onTimeUpdate,
  onLoadedMetadata,
  onPlayStateChange,
  onError,
}: ReportAudioPlayerProps) {
  const isScrubbingRef = useRef(false);
  const [scrubTime, setScrubTime] = useState<number | null>(null);

  const safeDuration = Number.isFinite(duration) && duration > 0 ? duration : 0;
  const effectiveTime = scrubTime ?? currentTime;
  const clampedCurrent =
    safeDuration > 0 ? Math.min(effectiveTime, safeDuration) : effectiveTime;
  const progressPct =
    safeDuration > 0
      ? Math.max(0, Math.min(100, (clampedCurrent / safeDuration) * 100))
      : 0;

  const commitScrub = () => {
    if (!isScrubbingRef.current) {
      return;
    }
    isScrubbingRef.current = false;
    const target = scrubTime;
    setScrubTime(null);
    if (target !== null) {
      onSeek(target);
    }
  };

  const topicTicks =
    safeDuration > 0
      ? events
          .filter(
            (e) =>
              e.event_type === "topic_start" ||
              e.event_type === "phase_change",
          )
          .map((e) => ({
            id: e.event_index,
            pct: Math.max(0, Math.min(100, (e.offset_sec / safeDuration) * 100)),
            label:
              (e.topic_id ? topicTitles?.[e.topic_id] : undefined) ??
              e.summary ??
              e.topic_id ??
              e.phase ??
              "Topic change",
          }))
      : [];

  return (
    <div
      role="region"
      aria-label="Interview recording audio player"
      className="sticky bottom-0 z-20 -mx-4 mt-10 border-t border-separator bg-background/95 backdrop-blur sm:-mx-6"
    >
      <audio
        ref={audioRef}
        src={audioUrl}
        preload="metadata"
        onTimeUpdate={(e) => {
          if (!isScrubbingRef.current) {
            onTimeUpdate(e.currentTarget.currentTime);
          }
        }}
        onLoadedMetadata={(e) => {
          onError(null);
          const d = e.currentTarget.duration;
          if (Number.isFinite(d) && d > 0) {
            onLoadedMetadata(d);
          }
        }}
        onPlay={() => {
          onError(null);
          onPlayStateChange(true);
        }}
        onPause={() => onPlayStateChange(false)}
        onEnded={() => onPlayStateChange(false)}
        onError={() =>
          onError(
            "Unable to load the audio recording. Press Retry to reload playback.",
          )
        }
      />

      <div className={`${APP_CONTAINER} space-y-2 py-3`}>
        {loadError ? (
          <div
            role="alert"
            className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-danger/25 bg-danger/5 px-3 py-1.5 text-xs text-danger"
          >
            <span>{loadError}</span>
            <button
              type="button"
              onClick={onRetryAudio}
              className="keyboard-focus pressable inline-flex h-6 items-center rounded border border-danger/30 bg-background px-2 text-xs font-medium text-danger transition-colors hover:bg-danger/10"
            >
              Retry
            </button>
          </div>
        ) : null}

        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2.5 sm:flex-nowrap">
          {/* Transport controls — always remain interactive even after a transient playback error */}
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={() => onSeek(Math.max(0, clampedCurrent - 10))}
              aria-label="Rewind 10s"
              className="keyboard-focus pressable inline-flex h-8 items-center gap-1 rounded-md px-2 text-xs font-medium tabular-nums text-muted transition-colors hover:bg-surface-secondary hover:text-foreground"
            >
              <svg
                aria-hidden="true"
                viewBox="0 0 16 16"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.6"
                strokeLinecap="round"
                strokeLinejoin="round"
                className="size-3.5"
              >
                <path d="M3.5 6.5A5 5 0 1 1 4.4 11" />
                <path d="M3.5 3.5v3h3" />
              </svg>
              <span>10s</span>
            </button>

            <button
              type="button"
              onClick={onTogglePlay}
              aria-label={isPlaying ? "Pause recording" : "Play recording"}
              className="keyboard-focus pressable inline-flex size-9 items-center justify-center rounded-full bg-accent text-accent-foreground transition-opacity hover:opacity-90"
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

            <button
              type="button"
              onClick={() =>
                onSeek(
                  safeDuration > 0
                    ? Math.min(safeDuration, clampedCurrent + 10)
                    : clampedCurrent + 10,
                )
              }
              aria-label="Forward 10s"
              className="keyboard-focus pressable inline-flex h-8 items-center gap-1 rounded-md px-2 text-xs font-medium tabular-nums text-muted transition-colors hover:bg-surface-secondary hover:text-foreground"
            >
              <span>10s</span>
              <svg
                aria-hidden="true"
                viewBox="0 0 16 16"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.6"
                strokeLinecap="round"
                strokeLinejoin="round"
                className="size-3.5"
              >
                <path d="M12.5 6.5A5 5 0 1 0 11.6 11" />
                <path d="M12.5 3.5v3h-3" />
              </svg>
            </button>
          </div>

          {/* Custom studio scrubber with integrated topic chapter ticks */}
          <div className="order-first flex w-full basis-full flex-col gap-1 sm:order-none sm:w-auto sm:min-w-0 sm:flex-1 sm:basis-auto">
            {activeTopicLabel ? (
              <div className="hidden items-center justify-between text-[11px] text-muted sm:flex">
                <span className="truncate font-medium text-foreground/80">
                  {activeTopicLabel}
                </span>
              </div>
            ) : null}

            <div className="flex items-center gap-3">
              <span className="shrink-0 font-mono text-xs tabular-nums text-muted">
                {formatTimestamp(clampedCurrent)}
              </span>

              <div className="group relative flex h-6 flex-1 items-center">
                {/* Visual track */}
                <div
                  aria-hidden="true"
                  className="relative h-1.5 w-full overflow-hidden rounded-full bg-surface-tertiary"
                >
                  <div
                    className="h-full rounded-full bg-foreground transition-[width] duration-75"
                    style={{ width: `${progressPct}%` }}
                  />
                </div>

                {/* Topic chapter markers right on the rail */}
                {topicTicks.length > 0 ? (
                  <div
                    aria-hidden="true"
                    className="pointer-events-none absolute inset-x-0 flex items-center"
                  >
                    {topicTicks.map((tick) => (
                      <span
                        key={tick.id}
                        title={tick.label}
                        style={{ left: `${tick.pct}%` }}
                        className="absolute h-2.5 w-0.5 -translate-x-1/2 rounded-full bg-background ring-1 ring-muted/45"
                      />
                    ))}
                  </div>
                ) : null}

                {/* Visual playhead thumb */}
                <span
                  aria-hidden="true"
                  style={{ left: `${progressPct}%` }}
                  className="pointer-events-none absolute size-3 -translate-x-1/2 rounded-full bg-foreground shadow-sm transition-transform group-hover:scale-125 group-focus-within:scale-125 group-focus-within:ring-2 group-focus-within:ring-focus group-focus-within:ring-offset-2"
                />

                {/* Native accessible range overlay: 5s keyboard steps, commit drag on release */}
                <input
                  type="range"
                  min={0}
                  max={safeDuration || 1}
                  step={KEYBOARD_SEEK_STEP_SECONDS}
                  value={safeDuration > 0 ? clampedCurrent : 0}
                  disabled={safeDuration <= 0}
                  aria-label="Seek interview recording"
                  aria-valuetext={`${formatTimestamp(clampedCurrent)} of ${formatTimestamp(safeDuration)}`}
                  onPointerDown={() => {
                    isScrubbingRef.current = true;
                  }}
                  onTouchStart={() => {
                    isScrubbingRef.current = true;
                  }}
                  onChange={(e) => {
                    const nextSec = Number(e.target.value);
                    if (isScrubbingRef.current) {
                      setScrubTime(nextSec);
                    } else {
                      onSeek(nextSec);
                    }
                  }}
                  onPointerUp={commitScrub}
                  onPointerCancel={commitScrub}
                  onTouchEnd={commitScrub}
                  onTouchCancel={commitScrub}
                  className="absolute inset-0 h-full w-full cursor-pointer opacity-0 disabled:cursor-not-allowed"
                />
              </div>

              <span className="shrink-0 font-mono text-xs tabular-nums text-muted">
                {formatTimestamp(safeDuration)}
              </span>
            </div>
          </div>

          {/* Playback speed */}
          <button
            type="button"
            onClick={onCyclePlaybackRate}
            aria-label={`Playback speed ${playbackRate}x, click to change`}
            className="keyboard-focus pressable inline-flex h-8 min-w-[3.25rem] shrink-0 items-center justify-center rounded-md border border-separator bg-background px-2 font-mono text-xs font-medium tabular-nums text-foreground transition-colors hover:bg-surface-secondary"
          >
            {playbackRate}×
          </button>
        </div>
      </div>
    </div>
  );
}

export function getNextPlaybackRate(current: number): number {
  const idx = PLAYBACK_RATES.indexOf(
    current as (typeof PLAYBACK_RATES)[number],
  );
  return PLAYBACK_RATES[(idx + 1) % PLAYBACK_RATES.length];
}
