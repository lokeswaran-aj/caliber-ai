"use client";

import {
  saveAudioDevices,
  type SavedAudioDevices,
  useAudioDevices,
} from "@/hooks/use-audio-devices";
import type { InterviewDetail } from "@/lib/intake-api";
import { Alert, Button, Card, Chip, Separator, Spinner } from "@heroui/react";
import { useEffect, useRef, useState } from "react";
import { AudioDeviceSelect } from "./audio-device-select";

export interface PreCallLobbyProps {
  interview: InterviewDetail;
  isJoining: boolean;
  joinError: string | null;
  onJoin: (params: { devices: SavedAudioDevices }) => void;
}

export function PreCallLobby({
  interview,
  isJoining,
  joinError,
  onJoin,
}: PreCallLobbyProps) {
  const isRejoinMode = interview.status === "in_progress";
  const [showRejoinDevices, setShowRejoinDevices] = useState<boolean>(false);

  const audio = useAudioDevices(!isRejoinMode || showRejoinDevices);
  const { requestMicPreview } = audio;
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
    audio.stopPreview();
    onJoin({ devices });
  };

  const micBars = 14;
  const activeBars = Math.round(audio.micLevel * micBars);

  if (isRejoinMode) {
    return (
      <Card className="mx-auto w-full max-w-xl">
        <Card.Header className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Chip color="accent" variant="soft" size="sm">
              Session Active
            </Chip>
            <span className="text-xs text-muted">
              {interview.target_duration_min} min voice interview
            </span>
          </div>
          <Card.Title className="text-xl">Rejoin Your Live Interview</Card.Title>
          <Card.Description>
            Your interviewer is waiting for you to reconnect for{" "}
            <strong className="font-medium text-foreground">
              {interview.role_title}
            </strong>
            {interview.company_name ? ` at ${interview.company_name}` : ""}.
            Rejoin quickly before the 60-second grace window expires.
          </Card.Description>
        </Card.Header>

        <Card.Content className="space-y-4">
          {joinError ? (
            <Alert status="danger" role="alert">
              <Alert.Indicator />
              <Alert.Content>
                <Alert.Title>Could not rejoin interview</Alert.Title>
                <Alert.Description>{joinError}</Alert.Description>
              </Alert.Content>
            </Alert>
          ) : null}

          <div className="flex flex-wrap items-center gap-3">
            <Button
              variant="primary"
              size="lg"
              className="flex-1"
              isPending={isJoining}
              isDisabled={isJoining}
              onPress={handleJoinClick}
            >
              {({ isPending }) => (
                <>
                  {isPending ? <Spinner color="current" size="sm" /> : null}
                  {isPending ? "Rejoining room..." : "Rejoin Interview"}
                </>
              )}
            </Button>
          </div>

          <div className="pt-1">
            <button
              type="button"
              onClick={() => setShowRejoinDevices((prev) => !prev)}
              className="text-xs font-medium text-muted underline-offset-4 hover:text-foreground hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            >
              {showRejoinDevices
                ? "Hide audio device settings"
                : "Change microphone or speaker before rejoining"}
            </button>
          </div>

          {showRejoinDevices ? (
            <div className="space-y-3 rounded-xl border border-separator bg-surface-secondary/40 p-4">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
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
            </div>
          ) : null}
        </Card.Content>
      </Card>
    );
  }

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
      {/* Left column: Audio green room */}
      <Card className="lg:col-span-7">
        <Card.Header className="flex-row flex-wrap items-center justify-between gap-2">
          <div>
            <Card.Title>Audio Check</Card.Title>
            <Card.Description>
              Verify your microphone and speaker before entering the interview
              room
            </Card.Description>
          </div>
          <Chip
            color={
              audio.permissionState === "granted"
                ? "success"
                : audio.permissionState === "denied"
                  ? "danger"
                  : "default"
            }
            variant="soft"
            size="sm"
          >
            {audio.permissionState === "granted"
              ? "Mic ready"
              : audio.permissionState === "denied"
                ? "Mic blocked"
                : "Checking mic"}
          </Chip>
        </Card.Header>

        <Card.Content className="space-y-5">
          {audio.permissionError ? (
            <Alert status="danger" role="alert">
              <Alert.Indicator />
              <Alert.Content>
                <Alert.Title>Microphone access required</Alert.Title>
                <Alert.Description>{audio.permissionError}</Alert.Description>
              </Alert.Content>
            </Alert>
          ) : null}

          <div className="rounded-xl border border-separator bg-surface-secondary/50 p-4">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-medium uppercase tracking-wider text-muted">
                Microphone Input Level
              </span>
              <span className="text-xs text-muted">
                {audio.permissionState === "granted"
                  ? "Speak normally to test"
                  : "Awaiting permission"}
              </span>
            </div>
            <div
              className="mt-3 flex h-8 items-end gap-1.5"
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
                    className={`flex-1 rounded-full transition-all duration-75 ${
                      isLit ? "bg-accent" : "bg-separator/70"
                    }`}
                    style={{
                      height: `${30 + Math.round(((idx + 1) / micBars) * 70)}%`,
                    }}
                  />
                );
              })}
            </div>
            {audio.permissionState === "denied" ? (
              <div className="mt-3">
                <Button
                  size="sm"
                  variant="secondary"
                  onPress={() => void audio.requestMicPreview()}
                >
                  Retry Mic Check
                </Button>
              </div>
            ) : null}
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <AudioDeviceSelect
              label="Microphone"
              value={audio.selectedMicId}
              options={audio.microphones}
              emptyLabel="Default microphone"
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
              <div className="space-y-1.5 text-xs font-medium text-muted">
                <span>Speaker</span>
                <div className="flex h-10 items-center rounded-xl border border-separator bg-surface-secondary/50 px-3 text-xs font-normal text-muted">
                  Uses your system default speaker
                </div>
              </div>
            )}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <Button
              variant="secondary"
              size="sm"
              isDisabled={audio.isTestingSpeaker}
              onPress={() => void audio.testSpeaker()}
            >
              {audio.isTestingSpeaker ? "Playing chime..." : "Test Speaker"}
            </Button>
            <p className="text-xs text-muted">
              Headphones recommended to prevent echo.
            </p>
          </div>
        </Card.Content>
      </Card>

      {/* Right column: Blind briefing & Join CTA */}
      <Card className="lg:col-span-5">
        <Card.Header>
          <Card.Title>Ready to Begin?</Card.Title>
          <Card.Description>
            Voice-only technical interview tailored to your resume and role
          </Card.Description>
        </Card.Header>

        <Card.Content className="flex flex-1 flex-col justify-between gap-5">
          <div className="space-y-4">
            <dl className="space-y-2.5 text-sm">
              <div className="flex items-center justify-between gap-2">
                <dt className="text-muted">Role</dt>
                <dd className="text-right font-medium text-foreground">
                  {interview.role_title}
                </dd>
              </div>
              {interview.company_name ? (
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-muted">Company</dt>
                  <dd className="text-right font-medium text-foreground">
                    {interview.company_name}
                  </dd>
                </div>
              ) : null}
              <div className="flex items-center justify-between gap-2">
                <dt className="text-muted">Target length</dt>
                <dd className="text-right font-medium text-foreground">
                  ~{interview.target_duration_min} minutes
                </dd>
              </div>
              <div className="flex items-center justify-between gap-2">
                <dt className="text-muted">Format</dt>
                <dd className="text-right font-medium text-foreground">
                  Real-time voice (unseen questions)
                </dd>
              </div>
            </dl>

            <Separator />

            <p className="text-xs leading-relaxed text-muted">
              If your connection drops during the session, you have 60 seconds
              to rejoin without losing your progress.
            </p>
          </div>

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
                Allow microphone access in Audio Check above before joining.
              </p>
            ) : null}

            <Button
              variant="primary"
              size="lg"
              className="w-full"
              isPending={isJoining}
              isDisabled={isJoining || audio.permissionState === "denied"}
              onPress={handleJoinClick}
            >
              {({ isPending }) => (
                <>
                  {isPending ? <Spinner color="current" size="sm" /> : null}
                  {isPending ? "Connecting to room..." : "Join Interview"}
                </>
              )}
            </Button>
          </div>
        </Card.Content>
      </Card>
    </div>
  );
}
