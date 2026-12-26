"use client";

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";

const STORAGE_MIC_KEY = "caliber.audioInputDeviceId";
const STORAGE_SPEAKER_KEY = "caliber.audioOutputDeviceId";

const emptySubscribe = () => () => {};

function getSupportsAudioOutput(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof HTMLMediaElement !== "undefined" &&
    "setSinkId" in HTMLMediaElement.prototype
  );
}

export function useSupportsAudioOutputSelection(): boolean {
  return useSyncExternalStore(
    emptySubscribe,
    getSupportsAudioOutput,
    () => false,
  );
}

export interface SavedAudioDevices {
  audioInputDeviceId: string;
  audioOutputDeviceId: string;
}

export function loadSavedAudioDevices(): SavedAudioDevices {
  if (typeof window === "undefined") {
    return { audioInputDeviceId: "", audioOutputDeviceId: "" };
  }
  try {
    return {
      audioInputDeviceId: window.sessionStorage.getItem(STORAGE_MIC_KEY) ?? "",
      audioOutputDeviceId:
        window.sessionStorage.getItem(STORAGE_SPEAKER_KEY) ?? "",
    };
  } catch {
    return { audioInputDeviceId: "", audioOutputDeviceId: "" };
  }
}

export function saveAudioDevices(devices: SavedAudioDevices): void {
  if (typeof window === "undefined") {
    return;
  }
  try {
    if (devices.audioInputDeviceId) {
      window.sessionStorage.setItem(
        STORAGE_MIC_KEY,
        devices.audioInputDeviceId,
      );
    } else {
      window.sessionStorage.removeItem(STORAGE_MIC_KEY);
    }
    if (devices.audioOutputDeviceId) {
      window.sessionStorage.setItem(
        STORAGE_SPEAKER_KEY,
        devices.audioOutputDeviceId,
      );
    } else {
      window.sessionStorage.removeItem(STORAGE_SPEAKER_KEY);
    }
  } catch {
    // Ignore storage quota / privacy mode errors.
  }
}

export interface AudioDeviceOption {
  deviceId: string;
  label: string;
}

export type MicPermissionState = "idle" | "requesting" | "granted" | "denied";

export interface UseAudioDevicesResult {
  microphones: AudioDeviceOption[];
  speakers: AudioDeviceOption[];
  selectedMicId: string;
  selectedSpeakerId: string;
  setSelectedMicId: (deviceId: string) => void;
  setSelectedSpeakerId: (deviceId: string) => void;
  permissionState: MicPermissionState;
  permissionError: string | null;
  micLevel: number;
  supportsOutputSelection: boolean;
  isTestingSpeaker: boolean;
  requestMicPreview: (deviceId?: string) => Promise<void>;
  stopPreview: () => void;
  testSpeaker: () => Promise<void>;
}

export function useAudioDevices(autoStart: boolean): UseAudioDevicesResult {
  const [microphones, setMicrophones] = useState<AudioDeviceOption[]>([]);
  const [speakers, setSpeakers] = useState<AudioDeviceOption[]>([]);
  const [selectedMicId, setSelectedMicIdState] = useState<string>(
    () => loadSavedAudioDevices().audioInputDeviceId,
  );
  const [selectedSpeakerId, setSelectedSpeakerIdState] = useState<string>(
    () => loadSavedAudioDevices().audioOutputDeviceId,
  );
  const [permissionState, setPermissionState] =
    useState<MicPermissionState>("idle");
  const [permissionError, setPermissionError] = useState<string | null>(null);
  const [micLevel, setMicLevel] = useState<number>(0);
  const [isTestingSpeaker, setIsTestingSpeaker] = useState<boolean>(false);
  const supportsOutputSelection = useSupportsAudioOutputSelection();

  const streamRef = useRef<MediaStream | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const rafRef = useRef<number | null>(null);
  const mountedRef = useRef<boolean>(true);
  const previewRequestIdRef = useRef<number>(0);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const stopPreview = useCallback(() => {
    previewRequestIdRef.current += 1;
    if (rafRef.current !== null) {
      window.cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    if (streamRef.current) {
      for (const track of streamRef.current.getTracks()) {
        track.stop();
      }
      streamRef.current = null;
    }
    if (audioCtxRef.current) {
      void audioCtxRef.current.close().catch(() => {});
      audioCtxRef.current = null;
    }
    if (mountedRef.current) {
      setMicLevel(0);
    }
  }, []);

  const refreshDevices = useCallback(async () => {
    if (
      typeof navigator === "undefined" ||
      !navigator.mediaDevices?.enumerateDevices
    ) {
      return;
    }
    try {
      const devices = await navigator.mediaDevices.enumerateDevices();
      if (!mountedRef.current) {
        return;
      }
      const mics: AudioDeviceOption[] = [];
      const outs: AudioDeviceOption[] = [];
      let micIdx = 1;
      let outIdx = 1;
      for (const d of devices) {
        if (!d.deviceId) {
          continue;
        }
        if (d.kind === "audioinput") {
          mics.push({
            deviceId: d.deviceId,
            label: d.label.trim() || `Microphone ${micIdx++}`,
          });
        } else if (d.kind === "audiooutput") {
          outs.push({
            deviceId: d.deviceId,
            label: d.label.trim() || `Speaker ${outIdx++}`,
          });
        }
      }
      setMicrophones(mics);
      setSpeakers(outs);

      setSelectedMicIdState((prev) => {
        if (mics.length === 0) {
          return prev;
        }
        if (prev && mics.some((m) => m.deviceId === prev)) {
          return prev;
        }
        return mics[0]?.deviceId ?? "";
      });
      setSelectedSpeakerIdState((prev) => {
        if (outs.length === 0) {
          return prev;
        }
        if (prev && outs.some((o) => o.deviceId === prev)) {
          return prev;
        }
        return outs[0]?.deviceId ?? "";
      });
    } catch {
      // Ignore enumerateDevices failures when permissions are not granted yet.
    }
  }, []);

  const requestMicPreview = useCallback(
    async (overrideDeviceId?: string) => {
      if (
        typeof navigator === "undefined" ||
        !navigator.mediaDevices?.getUserMedia
      ) {
        setPermissionState("denied");
        setPermissionError(
          "This browser does not support microphone capture. Try Chrome, Edge, or Safari.",
        );
        return;
      }

      stopPreview();
      const requestId = previewRequestIdRef.current;
      setPermissionState("requesting");
      setPermissionError(null);

      const targetDevice = overrideDeviceId ?? selectedMicId;
      const audioConstraint: MediaTrackConstraints | boolean = targetDevice
        ? {
            deviceId: { ideal: targetDevice },
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
          }
        : {
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
          };

      try {
        const stream = await navigator.mediaDevices.getUserMedia({
          audio: audioConstraint,
          video: false,
        });
        if (!mountedRef.current || requestId !== previewRequestIdRef.current) {
          for (const track of stream.getTracks()) {
            track.stop();
          }
          return;
        }

        streamRef.current = stream;
        setPermissionState("granted");
        await refreshDevices();

        if (!mountedRef.current || requestId !== previewRequestIdRef.current) {
          return;
        }

        const activeTrack = stream.getAudioTracks()[0];
        const activeId = activeTrack?.getSettings().deviceId;
        if (activeId) {
          setSelectedMicIdState(activeId);
        }

        const AudioCtx =
          window.AudioContext ||
          (
            window as unknown as {
              webkitAudioContext?: typeof AudioContext;
            }
          ).webkitAudioContext;
        if (!AudioCtx) {
          return;
        }

        const ctx = new AudioCtx();
        audioCtxRef.current = ctx;
        const source = ctx.createMediaStreamSource(stream);
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 256;
        analyser.smoothingTimeConstant = 0.75;
        source.connect(analyser);

        const data = new Uint8Array(analyser.frequencyBinCount);
        const tick = () => {
          if (
            !mountedRef.current ||
            !audioCtxRef.current ||
            requestId !== previewRequestIdRef.current
          ) {
            return;
          }
          analyser.getByteTimeDomainData(data);
          let sumSq = 0;
          for (let i = 0; i < data.length; i += 1) {
            const normalized = (data[i] - 128) / 128;
            sumSq += normalized * normalized;
          }
          const rms = Math.sqrt(sumSq / data.length);
          const scaled = Math.min(1, rms * 3.8);
          setMicLevel(scaled);
          rafRef.current = window.requestAnimationFrame(tick);
        };
        rafRef.current = window.requestAnimationFrame(tick);
      } catch (err) {
        if (!mountedRef.current || requestId !== previewRequestIdRef.current) {
          return;
        }
        setPermissionState("denied");
        const domErr = err as { name?: string };
        if (domErr?.name === "NotFoundError") {
          setPermissionError(
            "No microphone was found. Connect a microphone and click Retry Mic Check.",
          );
        } else {
          setPermissionError(
            "Microphone access was blocked. Allow microphone permission in your browser's site settings, then retry.",
          );
        }
      }
    },
    [refreshDevices, selectedMicId, stopPreview],
  );

  useEffect(() => {
    if (!autoStart) {
      const timer = window.setTimeout(() => {
        void refreshDevices();
      }, 0);
      return () => {
        window.clearTimeout(timer);
        stopPreview();
      };
    }

    const timer = window.setTimeout(() => {
      void requestMicPreview();
    }, 0);
    const mediaDevices = navigator.mediaDevices;
    const handleChange = () => {
      void refreshDevices();
    };
    mediaDevices?.addEventListener?.("devicechange", handleChange);
    return () => {
      window.clearTimeout(timer);
      mediaDevices?.removeEventListener?.("devicechange", handleChange);
      stopPreview();
    };
    // Run only when autoStart toggles; device changes are triggered via setSelectedMicId.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoStart]);

  const setSelectedMicId = useCallback(
    (deviceId: string) => {
      setSelectedMicIdState(deviceId);
      saveAudioDevices({
        audioInputDeviceId: deviceId,
        audioOutputDeviceId: selectedSpeakerId,
      });
      if (permissionState === "granted") {
        void requestMicPreview(deviceId);
      }
    },
    [permissionState, requestMicPreview, selectedSpeakerId],
  );

  const setSelectedSpeakerId = useCallback(
    (deviceId: string) => {
      setSelectedSpeakerIdState(deviceId);
      saveAudioDevices({
        audioInputDeviceId: selectedMicId,
        audioOutputDeviceId: deviceId,
      });
    },
    [selectedMicId],
  );

  const testSpeaker = useCallback(async () => {
    if (isTestingSpeaker || typeof window === "undefined") {
      return;
    }
    const AudioCtx =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext?: typeof AudioContext })
        .webkitAudioContext;
    if (!AudioCtx) {
      return;
    }

    setIsTestingSpeaker(true);
    const ctx = new AudioCtx();
    let audioEl: HTMLAudioElement | null = null;
    try {
      const now = ctx.currentTime;
      const gain = ctx.createGain();
      gain.gain.setValueAtTime(0.001, now);
      gain.gain.exponentialRampToValueAtTime(0.16, now + 0.03);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.36);

      const osc1 = ctx.createOscillator();
      osc1.type = "sine";
      osc1.frequency.setValueAtTime(523.25, now); // C5
      osc1.frequency.setValueAtTime(659.25, now + 0.14); // E5
      osc1.connect(gain);

      if (supportsOutputSelection && selectedSpeakerId) {
        const dest = ctx.createMediaStreamDestination();
        gain.connect(dest);
        audioEl = new Audio();
        audioEl.srcObject = dest.stream;
        const sinkCapable = audioEl as HTMLAudioElement & {
          setSinkId?: (id: string) => Promise<void>;
        };
        if (sinkCapable.setSinkId) {
          await sinkCapable.setSinkId(selectedSpeakerId).catch(() => {});
        }
        await audioEl.play().catch(() => {});
      } else {
        gain.connect(ctx.destination);
      }

      osc1.start(now);
      osc1.stop(now + 0.38);

      await new Promise<void>((resolve) => {
        window.setTimeout(resolve, 440);
      });
    } finally {
      if (audioEl) {
        audioEl.pause();
        audioEl.srcObject = null;
      }
      await ctx.close().catch(() => {});
      if (mountedRef.current) {
        setIsTestingSpeaker(false);
      }
    }
  }, [isTestingSpeaker, selectedSpeakerId, supportsOutputSelection]);

  return {
    microphones,
    speakers,
    selectedMicId,
    selectedSpeakerId,
    setSelectedMicId,
    setSelectedSpeakerId,
    permissionState,
    permissionError,
    micLevel,
    supportsOutputSelection,
    isTestingSpeaker,
    requestMicPreview,
    stopPreview,
    testSpeaker,
  };
}
