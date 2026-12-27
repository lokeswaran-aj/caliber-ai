"use client";

import {
  BarVisualizer,
  useConnectionState,
  useLocalParticipant,
  useVoiceAssistant,
} from "@livekit/components-react";
import { ConnectionState } from "livekit-client";
import { useEffect, useState } from "react";

export interface CallStageCanvasProps {
  roleTitle: string;
  companyName: string | null;
  candidateName: string;
  startedAtMs: number;
}

function formatTimer(totalSeconds: number): string {
  const clamped = Math.max(0, Math.floor(totalSeconds));
  const mins = Math.floor(clamped / 60);
  const secs = clamped % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

function getAgentStatusLabel(hasAgent: boolean, agentState: string): string {
  if (!hasAgent) {
    return "Connecting interviewer…";
  }
  switch (agentState) {
    case "speaking":
      return "Speaking";
    case "thinking":
      return "Thinking…";
    case "listening":
      return "Listening";
    case "initializing":
    case "connecting":
      return "Connecting interviewer…";
    default:
      return "Connected";
  }
}

export function CallStageCanvas({
  roleTitle,
  companyName,
  candidateName,
  startedAtMs,
}: CallStageCanvasProps) {
  const connectionState = useConnectionState();
  const { agent, state: agentState, audioTrack } = useVoiceAssistant();
  const { isMicrophoneEnabled, localParticipant } = useLocalParticipant();
  const [elapsedSec, setElapsedSec] = useState<number>(() =>
    Math.max(0, Math.floor((Date.now() - startedAtMs) / 1000)),
  );

  useEffect(() => {
    const tick = () => {
      setElapsedSec(
        Math.max(0, Math.floor((Date.now() - startedAtMs) / 1000)),
      );
    };
    tick();
    const id = window.setInterval(tick, 1000);
    return () => window.clearInterval(id);
  }, [startedAtMs]);

  const isConnected = connectionState === ConnectionState.Connected;
  const isReconnecting =
    connectionState === ConnectionState.Reconnecting ||
    connectionState === ConnectionState.SignalReconnecting;

  const isMuted = !isMicrophoneEnabled;
  const isCandidateSpeaking = !isMuted && localParticipant.isSpeaking;
  const agentStatusText = getAgentStatusLabel(Boolean(agent), agentState);

  const initials =
    candidateName
      .trim()
      .split(/\s+/)
      .slice(0, 2)
      .map((part) => part[0]?.toUpperCase() ?? "")
      .join("") || "YO";

  return (
    <div className="flex min-h-0 flex-1 flex-col bg-background">
      {/* Minimal call header */}
      <header className="flex h-14 shrink-0 items-center justify-between gap-4 border-b border-separator px-4 sm:px-6">
        <div className="min-w-0">
          <h1 className="truncate text-sm font-semibold tracking-tight text-foreground sm:text-base">
            {roleTitle}
          </h1>
          {companyName ? (
            <p className="truncate text-xs text-muted">{companyName}</p>
          ) : null}
        </div>

        <div className="flex shrink-0 items-center gap-4">
          <span className="inline-flex items-center gap-2 text-xs font-medium text-foreground">
            <span
              aria-hidden="true"
              className={`size-2 rounded-full ${
                isConnected
                  ? "bg-tomato"
                  : isReconnecting
                    ? "bg-warning"
                    : "bg-muted"
              }`}
            />
            {isConnected
              ? "Live"
              : isReconnecting
                ? "Reconnecting…"
                : "Connecting…"}
          </span>
          <span
            aria-label="Elapsed interview time"
            className="text-sm font-medium tabular-nums text-muted"
          >
            {formatTimer(elapsedSec)}
          </span>
        </div>
      </header>

      {/* Main studio voice stage */}
      <div className="flex min-h-0 flex-1 flex-col items-center justify-center overflow-y-auto px-4 py-10 sm:px-8">
        <section
          aria-label="AI Interviewer"
          className="flex w-full max-w-md flex-col items-center text-center"
        >
          <div
            className={`flex size-20 items-center justify-center rounded-full border transition-colors sm:size-24 ${
              agentState === "speaking"
                ? "border-foreground bg-surface-secondary"
                : "border-separator bg-background"
            }`}
          >
            <svg
              aria-hidden="true"
              viewBox="0 0 24 26"
              fill="none"
              className="h-9 w-auto"
            >
              <path
                d="M7.5 15.5 5.5 24M17.5 16l2.2 8"
                stroke="currentColor"
                strokeWidth="1.9"
                strokeLinecap="round"
              />
              <path
                d="M5.6 3.5c.2 4.4.4 7.2 1.2 9 .6 1.3 1.7 1.7 3.2 1.7h8.5"
                stroke="var(--tomato)"
                strokeWidth="4.6"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </div>

          <p className="mt-5 text-base font-semibold tracking-tight text-foreground sm:text-lg">
            Caliber AI Interviewer
          </p>
          <p
            className="mt-1 text-sm text-muted"
            role="status"
            aria-live="polite"
          >
            {agentStatusText}
          </p>

          <div
            className="mt-8 flex h-16 w-full max-w-xs items-center justify-center"
            aria-hidden="true"
          >
            {audioTrack ? (
              <BarVisualizer
                state={agentState}
                barCount={7}
                trackRef={audioTrack}
                className="flex h-14 w-full items-center justify-center gap-2 [&_[data-lk-bar]]:w-2 [&_[data-lk-bar]]:rounded-full [&_[data-lk-bar]]:bg-surface-tertiary [&_[data-lk-highlighted=true]]:bg-foreground"
              />
            ) : (
              <div className="flex h-14 items-center gap-2">
                {[28, 44, 62, 48, 62, 44, 28].map((pct, idx) => (
                  <span
                    key={idx}
                    className="w-2 rounded-full bg-surface-tertiary"
                    style={{ height: `${pct}%`, minHeight: "10px" }}
                  />
                ))}
              </div>
            )}
          </div>
        </section>

        {/* Quiet candidate microphone indicator */}
        <section
          aria-label="Your microphone status"
          className="mt-12 flex w-full max-w-sm items-center justify-between gap-3 border-t border-separator pt-4"
        >
          <div className="flex min-w-0 items-center gap-2.5">
            <div className="flex size-8 shrink-0 items-center justify-center rounded-full bg-surface-secondary text-xs font-medium text-foreground">
              {initials}
            </div>
            <div className="min-w-0">
              <p className="truncate text-sm font-medium text-foreground">
                {candidateName || "You"}
              </p>
              <p className="text-xs text-muted">
                {isMuted
                  ? "Microphone muted"
                  : isCandidateSpeaking
                    ? "Speaking…"
                    : "Microphone active"}
              </p>
            </div>
          </div>

          <span
            className={`shrink-0 text-xs font-medium ${
              isMuted
                ? "text-danger"
                : isCandidateSpeaking
                  ? "text-foreground"
                  : "text-muted"
            }`}
          >
            {isMuted ? "Muted" : isCandidateSpeaking ? "Speaking" : "Ready"}
          </span>
        </section>
      </div>
    </div>
  );
}
