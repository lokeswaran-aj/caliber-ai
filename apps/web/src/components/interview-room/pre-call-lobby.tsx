"use client";

import { InlineSpinner } from "@/components/inline-spinner";
import {
  saveAudioDevices,
  type SavedAudioDevices,
  useAudioDevices,
} from "@/hooks/use-audio-devices";
import type { InterviewDetail } from "@/lib/intake-api";
import { Alert, Button } from "@heroui/react";
import { useEffect, useRef, useState } from "react";
import { AudioDeviceSelect } from "./audio-device-select";

export interface PreCallLobbyProps {
  interview: InterviewDetail;
  joinError: string | null;
  onJoin: (params: { devices: SavedAudioDevices }) => void;
}

export function PreCallLobby({
  interview,
  joinError,
  onJoin,
}: PreCallLobbyProps) {
  const isRejoinMode = interview.status === "in_progress";
  const [showRejoinDevices, setShowRejoinDevices] = useState<boolean>(false);

  const audio = useAudioDevices(!isRejoinMode || showRejoinDevices);
  const { requestMicPreview, stopPreview } = audio;
  const prevJoinErrorRef = useRef<string | null>(joinError);

  // If Join fails after stopPreview() released the mic, restart the live mic meter
  // so the candidate isn't left looking at a dead meter back in the lobby.
  useEffect(() => {
    const previousError = prevJoinErrorRef.current;
    prevJoinErrorRef.current = joinError;
    if (!isRejoinMode && joinError && !previousError) {
      const timer = window.setTimeout(() => {
        void requestMicPreview();
      }, 0);
      return () => window.clearTimeout(timer);
    }
  }, [isRejoinMode, joinError, requestMicPreview]);

  const handleJoinClick = () => {
    const devices: SavedAudioDevices = {
      audioInputDeviceId: audio.selectedMicId,
      audioOutputDeviceId: audio.selectedSpeakerId,
    };
    saveAudioDevices(devices);
    stopPreview();
    onJoin({ devices });
  };

  const micBars = 16;
  const activeBars = Math.round(audio.micLevel * micBars);

  if (isRejoinMode) {
    return (
      <div className="max-w-xl space-y-6">
        <div className="space-y-2">
          <div className="flex items-center gap-2 text-xs font-medium text-foreground">
            <span
              aria-hidden="true"
              className="size-2 rounded-full bg-tomato"
            />
            <span>Session active</span>
          </div>
          <h2 className="text-lg font-semibold tracking-tight text-foreground sm:text-xl">
            Rejoin your live interview
          </h2>
          <p className="text-sm leading-relaxed text-muted">
            Your interviewer is waiting for you to reconnect for{" "}
            <strong className="font-medium text-foreground">
              {interview.role_title}
            </strong>
            {interview.company_name ? ` at ${interview.company_name}` : ""}.
            Rejoin before the 60-second grace window expires.
          </p>
        </div>

        {joinError ? (
          <Alert status="danger" role="alert">
            <Alert.Indicator />
            <Alert.Content>
              <Alert.Title>Could not rejoin interview</Alert.Title>
              <Alert.Description>{joinError}</Alert.Description>
            </Alert.Content>
          </Alert>
        ) : null}

        <div className="space-y-4">
          <Button
            variant="primary"
            size="md"
            onPress={handleJoinClick}
            className="font-medium"
          >
            Rejoin interview
          </Button>

          <div>
            <button
              type="button"
              onClick={() => setShowRejoinDevices((prev) => !prev)}
              className="keyboard-focus text-link rounded-sm text-xs font-medium text-muted hover:text-foreground"
            >
              {showRejoinDevices
                ? "Hide audio device settings"
                : "Change microphone or speaker before rejoining"}
            </button>
          </div>

          {showRejoinDevices ? (
            <div className="grid grid-cols-1 gap-4 border-t border-separator pt-4 sm:grid-cols-2">
              <AudioDeviceSelect
                label="Microphone"
                value={audio.selectedMicId}
                options={audio.microphones}
                emptyLabel="Default microphone"
                compact
                onChange={audio.setSelectedMicId}
              />

              {audio.supportsOutputSelection ? (
                <AudioDeviceSelect
                  label="Speaker"
                  value={audio.selectedSpeakerId}
                  options={audio.speakers}
                  emptyLabel="Default speaker"
                  compact
                  onChange={audio.setSelectedSpeakerId}
                />
              ) : null}
            </div>
          ) : null}
        </div>
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 items-start gap-8 lg:grid-cols-12 lg:gap-10">
      {/* Left column: Flat audio check */}
      <section
        aria-labelledby="audio-check-heading"
        className="space-y-6 lg:col-span-7"
      >
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div>
            <h2
              id="audio-check-heading"
              className="text-base font-semibold tracking-tight text-foreground"
            >
              Mic and speaker check
            </h2>
            <p className="mt-0.5 text-sm text-muted">
              Speak a few words to check your input level and play a test chime
              before joining.
            </p>
          </div>
          <span
            className={`text-xs font-medium ${
              audio.permissionState === "granted"
                ? "text-success"
                : audio.permissionState === "denied"
                  ? "text-danger"
                  : "text-muted"
            }`}
          >
            {audio.permissionState === "granted"
              ? "Mic ready"
              : audio.permissionState === "denied"
                ? "Mic blocked"
                : "Checking mic…"}
          </span>
        </div>

        {audio.permissionError ? (
          <Alert status="danger" role="alert">
            <Alert.Indicator />
            <Alert.Content>
              <Alert.Title>Microphone access required</Alert.Title>
              <Alert.Description>{audio.permissionError}</Alert.Description>
            </Alert.Content>
          </Alert>
        ) : null}

        <div className="space-y-2">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-muted">
              Microphone level
            </span>
            <span className="text-xs text-muted">
              {audio.permissionState === "granted"
                ? "Speak normally to test"
                : "Awaiting permission"}
            </span>
          </div>
          <div
            className="flex h-7 items-end gap-1.5"
            role="meter"
            aria-label="Microphone input level"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.round(audio.micLevel * 100)}
          >
            {Array.from({ length: micBars }).map((_, idx) => {
              const isLit = idx < activeBars;
              return (
                <span
                  key={idx}
                  className={`flex-1 rounded-sm transition-colors duration-75 ${
                    isLit ? "bg-foreground" : "bg-surface-tertiary"
                  }`}
                  style={{
                    height: `${32 + Math.round(((idx + 1) / micBars) * 68)}%`,
                  }}
                />
              );
            })}
          </div>
          {audio.permissionState === "denied" ? (
            <div className="pt-2">
              <Button
                size="sm"
                variant="secondary"
                onPress={() => void audio.requestMicPreview()}
              >
                Retry mic check
              </Button>
            </div>
          ) : null}
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <AudioDeviceSelect
            label="Microphone"
            value={audio.selectedMicId}
            options={audio.microphones}
            emptyLabel="System default microphone"
            disabled={audio.microphones.length === 0}
            onChange={audio.setSelectedMicId}
          />

          {audio.supportsOutputSelection ? (
            <AudioDeviceSelect
              label="Speaker"
              value={audio.selectedSpeakerId}
              options={audio.speakers}
              emptyLabel="System default speaker"
              disabled={audio.speakers.length === 0}
              onChange={audio.setSelectedSpeakerId}
            />
          ) : (
            <div className="space-y-1">
              <span className="block text-xs font-medium text-muted">
                Speaker
              </span>
              <div className="flex h-10 items-center rounded-lg border border-separator bg-surface-secondary/50 px-3 text-sm text-muted">
                System default speaker
              </div>
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <Button
            variant="secondary"
            size="sm"
            isPending={audio.isTestingSpeaker}
            isDisabled={audio.isTestingSpeaker}
            onPress={() => void audio.testSpeaker()}
          >
            {({ isPending }) => (
              <>
                {isPending ? <InlineSpinner /> : null}
                {isPending ? "Playing chime…" : "Play test sound"}
              </>
            )}
          </Button>
          <p className="text-xs text-muted">
            Headphones help prevent echo during the call.
          </p>
        </div>
      </section>

      {/* Right column: Flat blind briefing & Join CTA */}
      <aside
        aria-labelledby="ready-to-join-heading"
        className="space-y-5 border-t border-separator pt-6 lg:col-span-5 lg:border-l lg:border-t-0 lg:pl-10 lg:pt-0"
      >
        <div>
          <h2
            id="ready-to-join-heading"
            className="text-base font-semibold tracking-tight text-foreground"
          >
            Before you join
          </h2>
          <p className="mt-0.5 text-sm text-muted">
            Questions stay unseen so the conversation feels like a real round.
          </p>
        </div>

        <dl className="divide-y divide-separator border-y border-separator text-sm">
          <div className="flex items-baseline justify-between gap-4 py-2.5">
            <dt className="text-muted">Role</dt>
            <dd className="text-right font-medium text-foreground">
              {interview.role_title}
            </dd>
          </div>
          {interview.company_name ? (
            <div className="flex items-baseline justify-between gap-4 py-2.5">
              <dt className="text-muted">Company</dt>
              <dd className="text-right font-medium text-foreground">
                {interview.company_name}
              </dd>
            </div>
          ) : null}
          {interview.round_number > 1 ? (
            <div className="flex items-baseline justify-between gap-4 py-2.5">
              <dt className="text-muted">Round</dt>
              <dd className="text-right font-medium tabular-nums text-foreground">
                Round {interview.round_number} (Retake)
              </dd>
            </div>
          ) : null}
          <div className="flex items-baseline justify-between gap-4 py-2.5">
            <dt className="text-muted">Target length</dt>
            <dd className="text-right font-medium tabular-nums text-foreground">
              {interview.target_duration_min} min
            </dd>
          </div>
          <div className="flex items-baseline justify-between gap-4 py-2.5">
            <dt className="text-muted">Format</dt>
            <dd className="text-right font-medium text-foreground">
              Live voice
            </dd>
          </div>
        </dl>

        <p className="text-xs leading-relaxed text-muted">
          If your connection drops mid-call, you have 60 seconds to rejoin
          without losing your place.
        </p>

        <div className="space-y-3">
          {joinError ? (
            <Alert status="danger" role="alert">
              <Alert.Indicator />
              <Alert.Content>
                <Alert.Title>Unable to join interview</Alert.Title>
                <Alert.Description>{joinError}</Alert.Description>
              </Alert.Content>
            </Alert>
          ) : null}

          {audio.permissionState === "denied" ? (
            <p className="text-xs text-danger" role="status">
              Allow microphone access on the left before joining.
            </p>
          ) : null}

          <Button
            variant="primary"
            size="md"
            className="w-full font-medium"
            isDisabled={audio.permissionState === "denied"}
            onPress={handleJoinClick}
          >
            Join interview
          </Button>
        </div>
      </aside>
    </div>
  );
}
