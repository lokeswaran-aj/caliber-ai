"use client";

import { InlineSpinner } from "@/components/inline-spinner";
import type { SavedAudioDevices } from "@/hooks/use-audio-devices";
import {
  LiveKitRoom,
  RoomAudioRenderer,
  useLocalParticipant,
  useRoomContext,
  useTranscriptions,
  useVoiceAssistant,
} from "@livekit/components-react";
import { Alert, Button } from "@heroui/react";
import {
  type DisconnectReason,
  MediaDeviceFailure,
  RoomEvent,
  type RoomOptions,
} from "livekit-client";
import { useCallback, useEffect, useState } from "react";
import { CallControlDock } from "./call-control-dock";
import { CallStageCanvas } from "./call-stage-canvas";
import { CaptionsDrawer } from "./captions-drawer";

const AGENT_JOIN_TIMEOUT_MS = 20_000;

export interface LiveInterviewStageProps {
  serverUrl: string;
  participantToken: string;
  roleTitle: string;
  companyName: string | null;
  candidateName: string;
  startedAtMs: number;
  initialDevices: SavedAudioDevices;
  isEnding: boolean;
  isRetrying: boolean;
  onConfirmEnd: () => void;
  onRetryStartup: () => void;
  onCancelStartup: () => void;
  onRoomDisconnected: (reason?: DisconnectReason) => void;
}

function describeMediaDeviceFailure(failure?: MediaDeviceFailure): string {
  switch (failure) {
    case MediaDeviceFailure.PermissionDenied:
      return "Microphone permission was blocked. Allow microphone access in your browser settings, then reload to rejoin.";
    case MediaDeviceFailure.NotFound:
      return "No microphone was found. Connect a microphone or choose another device from Audio below.";
    case MediaDeviceFailure.DeviceInUse:
      return "Your microphone is currently in use by another app. Close the other app or pick another device from Audio below.";
    default:
      return "Could not access your microphone. Check your browser audio settings or choose another device from Audio below.";
  }
}

interface LiveRoomInnerProps {
  roleTitle: string;
  companyName: string | null;
  candidateName: string;
  startedAtMs: number;
  isEnding: boolean;
  isRetrying: boolean;
  roomError: string | null;
  onDismissRoomError: () => void;
  onConfirmEnd: () => void;
  onRetryStartup: () => void;
  onCancelStartup: () => void;
}

function LiveRoomInner({
  roleTitle,
  companyName,
  candidateName,
  startedAtMs,
  isEnding,
  isRetrying,
  roomError,
  onDismissRoomError,
  onConfirmEnd,
  onRetryStartup,
  onCancelStartup,
}: LiveRoomInnerProps) {
  const room = useRoomContext();
  const { agent } = useVoiceAssistant();
  const { localParticipant } = useLocalParticipant();
  const transcriptions = useTranscriptions();

  const [showCaptions, setShowCaptions] = useState(false);
  const [canPlaybackAudio, setCanPlaybackAudio] = useState<boolean>(
    () => room.canPlaybackAudio,
  );
  const [agentTimedOut, setAgentTimedOut] = useState(false);
  const [hasSeenAgent, setHasSeenAgent] = useState<boolean>(
    () => Boolean(agent) || room.remoteParticipants.size > 0,
  );

  // Track browser autoplay unlock state.
  useEffect(() => {
    const onPlaybackChange = () => {
      setCanPlaybackAudio(room.canPlaybackAudio);
    };
    room.on(RoomEvent.AudioPlaybackStatusChanged, onPlaybackChange);
    return () => {
      room.off(RoomEvent.AudioPlaybackStatusChanged, onPlaybackChange);
    };
  }, [room]);

  // Remember once an agent has joined so mid-call reconnects show reconnect copy
  // rather than initial-startup copy.
  useEffect(() => {
    if (!agent) {
      return;
    }
    const timer = window.setTimeout(() => {
      setHasSeenAgent(true);
      setAgentTimedOut(false);
    }, 0);
    return () => window.clearTimeout(timer);
  }, [agent]);

  // 20-second no-agent warning with safe Retry & Cancel / Return to Rejoin actions.
  useEffect(() => {
    if (agent) {
      return;
    }
    const timer = window.setTimeout(() => {
      setAgentTimedOut(true);
    }, AGENT_JOIN_TIMEOUT_MS);
    const onParticipantConnected = () => {
      setHasSeenAgent(true);
      setAgentTimedOut(false);
    };
    room.on(RoomEvent.ParticipantConnected, onParticipantConnected);
    return () => {
      window.clearTimeout(timer);
      room.off(RoomEvent.ParticipantConnected, onParticipantConnected);
    };
  }, [agent, room]);

  return (
    <div className="dashboard-font flex h-full flex-col overflow-hidden bg-background text-foreground">
      <RoomAudioRenderer />

      {roomError ? (
        <div className="shrink-0 border-b border-separator bg-background px-4 py-3">
          <div className="mx-auto max-w-3xl">
            <Alert status="danger" role="alert">
              <Alert.Indicator />
              <Alert.Content className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <Alert.Title>Audio or connection issue</Alert.Title>
                  <Alert.Description>{roomError}</Alert.Description>
                </div>
                <Button
                  size="sm"
                  variant="secondary"
                  className="shrink-0"
                  onPress={onDismissRoomError}
                >
                  Dismiss
                </Button>
              </Alert.Content>
            </Alert>
          </div>
        </div>
      ) : null}

      {!canPlaybackAudio ? (
        <div className="shrink-0 border-b border-separator bg-warning-soft px-4 py-2.5">
          <div className="mx-auto flex max-w-4xl flex-wrap items-center justify-between gap-2">
            <p className="text-xs font-medium text-foreground">
              Your browser paused audio playback. Click to hear your
              interviewer.
            </p>
            <Button
              size="sm"
              variant="primary"
              onPress={() => void room.startAudio()}
            >
              Enable interviewer audio
            </Button>
          </div>
        </div>
      ) : null}

      {agentTimedOut && !agent ? (
        <div className="shrink-0 border-b border-separator bg-background px-4 py-3">
          <div className="mx-auto max-w-3xl">
            <Alert status="warning" role="alert">
              <Alert.Indicator />
              <Alert.Content className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <Alert.Title>
                    {hasSeenAgent
                      ? "Reconnecting to your interviewer"
                      : "Interviewer is taking longer than usual to join"}
                  </Alert.Title>
                  <Alert.Description>
                    {hasSeenAgent
                      ? "Your connection is recovering. You can keep waiting, retry connecting, or return to the rejoin screen."
                      : "You can keep waiting, retry with a fresh room connection, or cancel back to the lobby."}
                  </Alert.Description>
                </div>
                <div className="flex shrink-0 flex-wrap items-center gap-2">
                  <Button
                    size="sm"
                    variant="primary"
                    isPending={isRetrying}
                    isDisabled={isRetrying || isEnding}
                    onPress={onRetryStartup}
                  >
                    {({ isPending }) => (
                      <>
                        {isPending ? <InlineSpinner /> : null}
                        Retry
                      </>
                    )}
                  </Button>
                  <Button
                    size="sm"
                    variant="secondary"
                    isDisabled={isRetrying || isEnding}
                    onPress={onCancelStartup}
                  >
                    {hasSeenAgent ? "Return to rejoin" : "Cancel"}
                  </Button>
                </div>
              </Alert.Content>
            </Alert>
          </div>
        </div>
      ) : null}

      <div className="flex min-h-0 flex-1 flex-col overflow-hidden lg:flex-row">
        <CallStageCanvas
          roleTitle={roleTitle}
          companyName={companyName}
          candidateName={candidateName}
          startedAtMs={startedAtMs}
        />

        {showCaptions ? (
          <CaptionsDrawer
            transcriptions={transcriptions}
            localIdentity={localParticipant.identity}
            onClose={() => setShowCaptions(false)}
          />
        ) : null}
      </div>

      <CallControlDock
        showCaptions={showCaptions}
        onToggleCaptions={() => setShowCaptions((prev) => !prev)}
        isEnding={isEnding}
        onConfirmEnd={onConfirmEnd}
      />
    </div>
  );
}

export function LiveInterviewStage({
  serverUrl,
  participantToken,
  roleTitle,
  companyName,
  candidateName,
  startedAtMs,
  initialDevices,
  isEnding,
  isRetrying,
  onConfirmEnd,
  onRetryStartup,
  onCancelStartup,
  onRoomDisconnected,
}: LiveInterviewStageProps) {
  // Freeze <LiveKitRoom> options at Join so mid-call device switches use room.switchActiveDevice
  // without recreating the Room instance and dropping the WebRTC connection.
  const [roomOptions] = useState<RoomOptions>(() => {
    const { audioInputDeviceId, audioOutputDeviceId } = initialDevices;
    return {
      adaptiveStream: true,
      dynacast: true,
      audioCaptureDefaults: audioInputDeviceId
        ? {
            deviceId: audioInputDeviceId,
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
          }
        : {
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
          },
      audioOutput: audioOutputDeviceId
        ? { deviceId: audioOutputDeviceId }
        : undefined,
    };
  });

  const [roomError, setRoomError] = useState<string | null>(null);

  const handleMediaDeviceFailure = useCallback(
    (failure?: MediaDeviceFailure) => {
      setRoomError(describeMediaDeviceFailure(failure));
    },
    [],
  );

  const handleRoomError = useCallback((error: Error) => {
    setRoomError(
      error.message ||
        "An audio connection error occurred. Check your microphone and network connection.",
    );
  }, []);

  return (
    <LiveKitRoom
      serverUrl={serverUrl}
      token={participantToken}
      connect={true}
      audio={true}
      video={false}
      options={roomOptions}
      onMediaDeviceFailure={handleMediaDeviceFailure}
      onError={handleRoomError}
      onDisconnected={onRoomDisconnected}
      className="h-dvh overflow-hidden"
    >
      <LiveRoomInner
        roleTitle={roleTitle}
        companyName={companyName}
        candidateName={candidateName}
        startedAtMs={startedAtMs}
        isEnding={isEnding}
        isRetrying={isRetrying}
        roomError={roomError}
        onDismissRoomError={() => setRoomError(null)}
        onConfirmEnd={onConfirmEnd}
        onRetryStartup={onRetryStartup}
        onCancelStartup={onCancelStartup}
      />
    </LiveKitRoom>
  );
}
