"use client";

import { InlineSpinner } from "@/components/inline-spinner";
import {
  loadSavedAudioDevices,
  saveAudioDevices,
  useSupportsAudioOutputSelection,
  type AudioDeviceOption,
} from "@/hooks/use-audio-devices";
import { useLocalParticipant, useRoomContext } from "@livekit/components-react";
import { AlertDialog, Button, Popover } from "@heroui/react";
import { useCallback, useEffect, useState } from "react";
import { AudioDeviceSelect } from "./audio-device-select";

export interface CallControlDockProps {
  showCaptions: boolean;
  onToggleCaptions: () => void;
  isEnding: boolean;
  onConfirmEnd: () => void;
}

function isEditableElement(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) {
    return false;
  }
  const tag = target.tagName.toLowerCase();
  return (
    tag === "input" ||
    tag === "textarea" ||
    tag === "select" ||
    target.isContentEditable
  );
}

export function CallControlDock({
  showCaptions,
  onToggleCaptions,
  isEnding,
  onConfirmEnd,
}: CallControlDockProps) {
  const room = useRoomContext();
  const { isMicrophoneEnabled, localParticipant } = useLocalParticipant();
  const [devicesOpen, setDevicesOpen] = useState(false);
  const [microphones, setMicrophones] = useState<AudioDeviceOption[]>([]);
  const [speakers, setSpeakers] = useState<AudioDeviceOption[]>([]);
  const [activeMicId, setActiveMicId] = useState<string>(
    () => loadSavedAudioDevices().audioInputDeviceId,
  );
  const [activeSpeakerId, setActiveSpeakerId] = useState<string>(
    () => loadSavedAudioDevices().audioOutputDeviceId,
  );
  const supportsOutput = useSupportsAudioOutputSelection();
  const [deviceError, setDeviceError] = useState<string | null>(null);

  const isMuted = !isMicrophoneEnabled;

  const toggleMute = useCallback(async () => {
    try {
      await localParticipant.setMicrophoneEnabled(isMuted);
    } catch {
      setDeviceError("Could not toggle microphone right now.");
    }
  }, [isMuted, localParticipant]);

  // Keyboard shortcut: press `M` to mute/unmute when not typing in an input.
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (
        !event.repeat &&
        event.key.toLowerCase() === "m" &&
        !event.metaKey &&
        !event.ctrlKey &&
        !event.altKey &&
        !isEditableElement(event.target)
      ) {
        event.preventDefault();
        void toggleMute();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [toggleMute]);

  const refreshDevices = useCallback(async () => {
    if (!navigator.mediaDevices?.enumerateDevices) {
      return;
    }
    try {
      const list = await navigator.mediaDevices.enumerateDevices();
      const mics: AudioDeviceOption[] = [];
      const outs: AudioDeviceOption[] = [];
      let mIdx = 1;
      let oIdx = 1;
      for (const d of list) {
        if (!d.deviceId) {
          continue;
        }
        if (d.kind === "audioinput") {
          mics.push({
            deviceId: d.deviceId,
            label: d.label.trim() || `Microphone ${mIdx++}`,
          });
        } else if (d.kind === "audiooutput") {
          outs.push({
            deviceId: d.deviceId,
            label: d.label.trim() || `Speaker ${oIdx++}`,
          });
        }
      }
      setMicrophones(mics);
      setSpeakers(outs);
    } catch {
      // Ignore enumeration errors.
    }
  }, []);

  const handleSwitchMic = async (deviceId: string) => {
    setDeviceError(null);
    setActiveMicId(deviceId);
    saveAudioDevices({
      audioInputDeviceId: deviceId,
      audioOutputDeviceId: activeSpeakerId,
    });
    try {
      await room.switchActiveDevice("audioinput", deviceId);
    } catch {
      setDeviceError("Failed to switch microphone.");
    }
  };

  const handleSwitchSpeaker = async (deviceId: string) => {
    setDeviceError(null);
    setActiveSpeakerId(deviceId);
    saveAudioDevices({
      audioInputDeviceId: activeMicId,
      audioOutputDeviceId: deviceId,
    });
    try {
      await room.switchActiveDevice("audiooutput", deviceId);
    } catch {
      setDeviceError("Failed to switch speaker.");
    }
  };

  return (
    <footer className="relative shrink-0 border-t border-separator bg-background px-4 py-3.5">
      <div className="mx-auto flex w-full max-w-2xl flex-wrap items-center justify-center gap-2.5 sm:gap-3">
        <Button
          variant={isMuted ? "danger" : "secondary"}
          aria-pressed={isMuted}
          onPress={() => void toggleMute()}
          className="font-medium"
        >
          {isMuted ? "Unmute (M)" : "Mute (M)"}
        </Button>

        <Popover
          isOpen={devicesOpen}
          onOpenChange={(open) => {
            setDevicesOpen(open);
            if (open) {
              void refreshDevices();
            }
          }}
        >
          <Button variant="secondary" className="font-medium">
            Audio
          </Button>
          <Popover.Content placement="top" offset={10} className="w-72">
            <Popover.Dialog className="dashboard-font space-y-3 p-4">
              <Popover.Heading className="text-sm font-semibold text-foreground">
                Audio devices
              </Popover.Heading>
              <div className="space-y-3">
                <AudioDeviceSelect
                  label="Microphone"
                  value={activeMicId}
                  options={microphones}
                  emptyLabel="System default microphone"
                  compact
                  onChange={(id) => void handleSwitchMic(id)}
                />

                {supportsOutput ? (
                  <AudioDeviceSelect
                    label="Speaker"
                    value={activeSpeakerId}
                    options={speakers}
                    emptyLabel="System default speaker"
                    compact
                    onChange={(id) => void handleSwitchSpeaker(id)}
                  />
                ) : null}

                {deviceError ? (
                  <p className="text-xs text-danger" role="alert">
                    {deviceError}
                  </p>
                ) : null}
              </div>
            </Popover.Dialog>
          </Popover.Content>
        </Popover>

        <Button
          variant={showCaptions ? "primary" : "secondary"}
          aria-pressed={showCaptions}
          onPress={onToggleCaptions}
          className="font-medium"
        >
          Captions
        </Button>

        <AlertDialog>
          <Button
            variant="danger"
            isPending={isEnding}
            isDisabled={isEnding}
            className="font-medium"
          >
            {({ isPending }) => (
              <>
                {isPending ? <InlineSpinner /> : null}
                End interview
              </>
            )}
          </Button>
          <AlertDialog.Backdrop>
            <AlertDialog.Container>
              <AlertDialog.Dialog className="dashboard-font sm:max-w-[420px]">
                <AlertDialog.CloseTrigger />
                <AlertDialog.Header>
                  <AlertDialog.Icon status="danger" />
                  <AlertDialog.Heading>End this interview?</AlertDialog.Heading>
                </AlertDialog.Header>
                <AlertDialog.Body>
                  <p className="text-sm leading-relaxed text-muted">
                    Ending now will close the live room and mark this interview
                    as completed. Completed interviews cannot be restarted.
                  </p>
                </AlertDialog.Body>
                <AlertDialog.Footer>
                  <Button slot="close" variant="tertiary">
                    Keep going
                  </Button>
                  <Button
                    slot="close"
                    variant="danger"
                    onPress={onConfirmEnd}
                  >
                    End interview
                  </Button>
                </AlertDialog.Footer>
              </AlertDialog.Dialog>
            </AlertDialog.Container>
          </AlertDialog.Backdrop>
        </AlertDialog>
      </div>
    </footer>
  );
}
