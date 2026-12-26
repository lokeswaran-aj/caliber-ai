"use client";

import {
  BarVisualizer,
  useConnectionState,
  useLocalParticipant,
  useVoiceAssistant,
} from "@livekit/components-react";
import { Chip } from "@heroui/react";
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

function getAgentStatusLabel(
  hasAgent: boolean,
  agentState: string,
): string {
  if (!hasAgent) {
    return "Connecting interviewer...";
  }
  switch (agentState) {
    case "speaking":
      return "Speaking";
    case "thinking":
      return "Thinking";
    case "listening":
      return "Listening";
    case "initializing":
    case "connecting":
      return "Connecting interviewer...";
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
      setElapsedSec(Math.max(0, Math.floor((Date.now() - startedAtMs) / 1000)));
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
    <div className="flex flex-1 flex-col">
      {/* Minimal call header */}
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-separator bg-surface/80 px-4 py-3 backdrop-blur-sm sm:px-6">
        <div className="min-w-0">
          <h1 className="truncate text-sm font-semibold text-foreground sm:text-base">
            {roleTitle}
          </h1>
          {companyName ? (
            <p className="truncate text-xs text-muted">{companyName}</p>
          ) : null}
        </div>

        <div className="flex items-center gap-3">
          <Chip
            color={
              isConnected ? "success" : isReconnecting ? "warning" : "default"
            }
            variant="soft"
            size="sm"
          >
            {isConnected
              ? "Live"
              : isReconnecting
                ? "Reconnecting..."
                : "Connecting..."}
          </Chip>
          <span
            aria-label="Elapsed interview time"
            className="rounded-full border border-separator bg-surface-secondary/70 px-3 py-1 font-mono text-xs font-medium text-foreground"
          >
            {formatTimer(elapsedSec)}
          </span>
        </div>
      </header>

      {/* Main studio voice stage */}
      <div className="relative flex flex-1 flex-col items-center justify-center gap-6 px-4 py-8 sm:px-8">
        {/* Primary Interviewer Tile */}
        <section
          aria-label="AI Interviewer"
          className={`flex w-full max-w-2xl flex-col items-center justify-center rounded-3xl border bg-surface px-6 py-10 shadow-sm transition-all sm:py-14 ${
            agentState === "speaking"
              ? "border-accent ring-2 ring-accent/25"
              : "border-separator"
          }`}
        >
          <div className="flex size-20 items-center justify-center rounded-full bg-accent/12 text-lg font-semibold tracking-tight text-accent sm:size-24">
            AI
          </div>

          <div className="mt-5 text-center">
            <p className="text-base font-semibold text-foreground sm:text-lg">
              Caliber AI Interviewer
            </p>
            <p
              className="mt-1 text-xs font-medium text-muted"
              role="status"
              aria-live="polite"
            >
              {agentStatusText}
            </p>
          </div>

          <div
            className="mt-7 flex h-14 w-full max-w-xs items-center justify-center"
            aria-hidden="true"
          >
            {audioTrack ? (
              <BarVisualizer
                state={agentState}
                barCount={7}
                trackRef={audioTrack}
                className="flex h-12 w-full items-center justify-center gap-1.5 [&_[data-lk-bar]]:w-2 [&_[data-lk-bar]]:rounded-full [&_[data-lk-bar]]:bg-accent/30 [&_[data-lk-highlighted=true]]:bg-accent"
              />
            ) : (
              <div className="flex items-center gap-1.5">
                {[28, 44, 62, 48, 62, 44, 28].map((pct, idx) => (
                  <span
                    key={idx}
                    className="w-2 animate-pulse rounded-full bg-separator"
                    style={{ height: `${pct}%`, minHeight: "10px" }}
                  />
                ))}
              </div>
            )}
          </div>
        </section>

        {/* Compact Candidate Self Tile */}
        <section
          aria-label="Your microphone status"
          className={`flex w-full max-w-2xl items-center justify-between gap-3 rounded-2xl border bg-surface/90 px-4 py-3 transition-all sm:w-auto sm:min-w-[280px] ${
            isCandidateSpeaking
              ? "border-accent ring-2 ring-accent/20"
              : "border-separator"
          }`}
        >
          <div className="flex min-w-0 items-center gap-3">
            <div className="flex size-10 shrink-0 items-center justify-center rounded-full bg-surface-secondary text-xs font-semibold text-foreground">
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
                    ? "Speaking..."
                    : "Microphone active"}
              </p>
            </div>
          </div>

          <Chip
            color={isMuted ? "danger" : isCandidateSpeaking ? "accent" : "default"}
            variant="soft"
            size="sm"
          >
            {isMuted ? "Muted" : isCandidateSpeaking ? "Active" : "Live"}
          </Chip>
        </section>
      </div>
    </div>
  );
}
