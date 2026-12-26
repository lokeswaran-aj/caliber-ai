"use client";

import { InlineSpinner } from "@/components/inline-spinner";
import { SetupSteps } from "@/components/intake/setup-steps";
import { getApiErrorMessage } from "@/lib/api-client";
import {
  createInterview,
  getJobDescription,
  getResume,
  intakeQueryKeys,
} from "@/lib/intake-api";
import { Alert, Button } from "@heroui/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useId, useRef, useState } from "react";

export interface AudioCheckClientProps {
  resumeId: string;
  jdId: string;
  durationMin: number;
}

interface AudioDeviceOption {
  deviceId: string;
  label: string;
}

export function AudioCheckClient({
  resumeId,
  jdId,
  durationMin,
}: AudioCheckClientProps) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const micSelectId = useId();
  const speakerSelectId = useId();

  const [micDevices, setMicDevices] = useState<AudioDeviceOption[]>([]);
  const [speakerDevices, setSpeakerDevices] = useState<AudioDeviceOption[]>([]);
  const [selectedMicId, setSelectedMicId] = useState<string>("");
  const [selectedSpeakerId, setSelectedSpeakerId] = useState<string>("");

  const [isMicTesting, setIsMicTesting] = useState(false);
  const [micLevel, setMicLevel] = useState(0);
  const [micDetectedVoice, setMicDetectedVoice] = useState(false);
  const [micVerified, setMicVerified] = useState(false);
  const [micError, setMicError] = useState<string | null>(null);

  const [isPlayingSpeaker, setIsPlayingSpeaker] = useState(false);
  const [speakerPlayed, setSpeakerPlayed] = useState(false);
  const [speakerVerified, setSpeakerVerified] = useState(false);
  const [speakerError, setSpeakerError] = useState<string | null>(null);

  const [startError, setStartError] = useState<string | null>(null);

  const streamRef = useRef<MediaStream | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const rafRef = useRef<number | null>(null);

  const resumeQuery = useQuery({
    queryKey: intakeQueryKeys.resume(resumeId),
    queryFn: ({ signal }) => getResume(resumeId, signal),
  });

  const jdQuery = useQuery({
    queryKey: intakeQueryKeys.jobDescription(jdId),
    queryFn: ({ signal }) => getJobDescription(jdId, signal),
  });

  const refreshDevices = useCallback(async () => {
    if (
      typeof navigator === "undefined" ||
      !navigator.mediaDevices?.enumerateDevices
    ) {
      return;
    }
    try {
      const devices = await navigator.mediaDevices.enumerateDevices();
      const mics = devices
        .filter((d) => d.kind === "audioinput")
        .map((d, idx) => ({
          deviceId: d.deviceId,
          label: d.label || `Microphone ${idx + 1}`,
        }));
      const speakers = devices
        .filter((d) => d.kind === "audiooutput")
        .map((d, idx) => ({
          deviceId: d.deviceId,
          label: d.label || `Speaker ${idx + 1}`,
        }));
      setMicDevices(mics);
      setSpeakerDevices(speakers);
    } catch {
      // Device enumeration can fail before permission; handled gracefully.
    }
  }, []);

  const stopMicTest = useCallback(() => {
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    if (streamRef.current) {
      for (const track of streamRef.current.getTracks()) {
        track.stop();
      }
      streamRef.current = null;
    }
    if (audioCtxRef.current) {
      void audioCtxRef.current.close().catch(() => undefined);
      audioCtxRef.current = null;
    }
    setIsMicTesting(false);
    setMicLevel(0);
  }, []);

  useEffect(() => {
    let cancelled = false;

    const loadDevices = async () => {
      if (
        typeof navigator === "undefined" ||
        !navigator.mediaDevices?.enumerateDevices
      ) {
        return;
      }
      try {
        const devices = await navigator.mediaDevices.enumerateDevices();
        if (cancelled) {
          return;
        }
        setMicDevices(
          devices
            .filter((d) => d.kind === "audioinput")
            .map((d, idx) => ({
              deviceId: d.deviceId,
              label: d.label || `Microphone ${idx + 1}`,
            })),
        );
        setSpeakerDevices(
          devices
            .filter((d) => d.kind === "audiooutput")
            .map((d, idx) => ({
              deviceId: d.deviceId,
              label: d.label || `Speaker ${idx + 1}`,
            })),
        );
      } catch {
        // Ignore enumeration errors before permission is granted.
      }
    };

    void loadDevices();
    navigator.mediaDevices?.addEventListener?.("devicechange", loadDevices);

    return () => {
      cancelled = true;
      navigator.mediaDevices?.removeEventListener?.("devicechange", loadDevices);
      stopMicTest();
    };
  }, [stopMicTest]);

  const startMicTest = async (overrideDeviceId?: string) => {
    setMicError(null);
    stopMicTest();

    if (
      typeof navigator === "undefined" ||
      !navigator.mediaDevices?.getUserMedia
    ) {
      setMicError(
        "This browser does not support microphone access. Try Chrome, Edge, or Safari.",
      );
      return;
    }

    const deviceIdToUse = overrideDeviceId ?? selectedMicId;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: deviceIdToUse ? { deviceId: { exact: deviceIdToUse } } : true,
      });
      streamRef.current = stream;
      setIsMicTesting(true);
      setMicVerified(true);
      void refreshDevices();

      const AudioContextCtor = window.AudioContext;
      if (AudioContextCtor) {
        const ctx = new AudioContextCtor();
        audioCtxRef.current = ctx;
        const source = ctx.createMediaStreamSource(stream);
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 256;
        source.connect(analyser);

        const data = new Uint8Array(analyser.frequencyBinCount);
        const tick = () => {
          analyser.getByteTimeDomainData(data);
          let sumSquares = 0;
          for (let i = 0; i < data.length; i++) {
            const normalized = (data[i] - 128) / 128;
            sumSquares += normalized * normalized;
          }
          const rms = Math.sqrt(sumSquares / data.length);
          const pct = Math.min(100, Math.round(rms * 320));
          setMicLevel(pct);
          if (pct >= 8) {
            setMicDetectedVoice(true);
          }
          rafRef.current = requestAnimationFrame(tick);
        };
        rafRef.current = requestAnimationFrame(tick);
      }
    } catch (err) {
      const name = err instanceof Error ? err.name : "";
      if (name === "NotAllowedError" || name === "PermissionDeniedError") {
        setMicError(
          "Microphone access was blocked. Allow microphone permission in your browser address bar, then try again.",
        );
      } else if (name === "NotFoundError") {
        setMicError(
          "No microphone was found on this device. Connect a microphone and try again.",
        );
      } else {
        setMicError("Could not start the microphone test. Try again.");
      }
      stopMicTest();
    }
  };

  const playSpeakerTest = async () => {
    setSpeakerError(null);
    if (typeof window === "undefined" || !window.AudioContext) {
      setSpeakerError("Web Audio playback is unavailable in this browser.");
      return;
    }

    try {
      setIsPlayingSpeaker(true);
      const ctx = new window.AudioContext();
      if (
        selectedSpeakerId &&
        "setSinkId" in ctx &&
        typeof (ctx as AudioContext & { setSinkId?: (id: string) => Promise<void> })
          .setSinkId === "function"
      ) {
        try {
          await (
            ctx as AudioContext & { setSinkId: (id: string) => Promise<void> }
          ).setSinkId(selectedSpeakerId);
        } catch {
          // Fall back to default speaker if sink selection fails.
        }
      }

      const now = ctx.currentTime;
      const playTone = (freq: number, startOffset: number, duration: number) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = "sine";
        osc.frequency.setValueAtTime(freq, now + startOffset);
        gain.gain.setValueAtTime(0.0001, now + startOffset);
        gain.gain.exponentialRampToValueAtTime(0.18, now + startOffset + 0.03);
        gain.gain.exponentialRampToValueAtTime(
          0.0001,
          now + startOffset + duration,
        );
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(now + startOffset);
        osc.stop(now + startOffset + duration + 0.02);
      };

      playTone(523.25, 0, 0.24);
      playTone(659.25, 0.22, 0.34);

      window.setTimeout(() => {
        void ctx.close().catch(() => undefined);
        setIsPlayingSpeaker(false);
        setSpeakerPlayed(true);
      }, 650);
    } catch {
      setIsPlayingSpeaker(false);
      setSpeakerError("Could not play the test sound. Check your speaker volume.");
    }
  };

  const createInterviewMutation = useMutation({
    mutationFn: () => {
      stopMicTest();
      return createInterview({
        resume_id: resumeId,
        job_description_id: jdId,
        target_duration_min: durationMin,
      });
    },
    onSuccess: (created) => {
      setStartError(null);
      queryClient.setQueryData(intakeQueryKeys.interview(created.id), created);
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.interviews(),
      });
      router.push(`/interviews/${created.id}`);
    },
    onError: (err) => {
      setStartError(getApiErrorMessage(err));
    },
  });

  const backToJobHref = `/interviews/new?${new URLSearchParams({
    resumeId,
    jdId,
    duration: String(durationMin),
  }).toString()}`;

  const resumeLabel = resumeQuery.data
    ? (resumeQuery.data.candidate_name ??
      resumeQuery.data.original_filename ??
      "Selected resume")
    : resumeQuery.isPending
      ? "Loading…"
      : "Selected resume";

  const jobLabel = jdQuery.data
    ? [jdQuery.data.role_title, jdQuery.data.company_name]
        .filter(Boolean)
        .join(", ") ||
      jdQuery.data.original_filename ||
      "Selected job"
    : jdQuery.isPending
      ? "Loading…"
      : "Selected job";

  return (
    <div className="max-w-2xl space-y-6">
      <div className="space-y-3">
        <SetupSteps
          current="audio"
          resumeHref="/interviews/new/resume"
          jobHref={backToJobHref}
        />
        <div>
          <h1 className="text-xl font-semibold tracking-tight sm:text-2xl">
            Check your mic and speaker
          </h1>
          <p className="mt-1 text-sm text-muted">
            Verify that your microphone picks up your voice and you can hear
            audio clearly before starting your interview.
          </p>
        </div>
      </div>

      <dl className="grid grid-cols-1 gap-3 border-y border-separator py-3.5 sm:grid-cols-[minmax(0,1fr)_minmax(0,2fr)_auto] sm:gap-6">
        <div className="min-w-0">
          <dt className="text-xs text-muted">Resume</dt>
          <dd className="mt-0.5 truncate text-sm font-medium">{resumeLabel}</dd>
        </div>
        <div className="min-w-0">
          <dt className="text-xs text-muted">Job</dt>
          <dd className="mt-0.5 truncate text-sm font-medium">{jobLabel}</dd>
        </div>
        <div>
          <dt className="text-xs text-muted">Length</dt>
          <dd className="mt-0.5 text-sm font-medium tabular-nums">
            {durationMin} min
          </dd>
        </div>
      </dl>

      <section aria-labelledby="mic-heading" className="space-y-3">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div>
            <h2
              id="mic-heading"
              className="text-base font-semibold tracking-tight"
            >
              Microphone
            </h2>
            <p className="mt-0.5 text-sm text-muted">
              Speak a few words and watch the input bar respond.
            </p>
          </div>
          {micDetectedVoice ? (
            <span className="text-xs font-medium text-success">
              Voice detected
            </span>
          ) : micVerified ? (
            <span className="text-xs font-medium text-success">
              Microphone connected
            </span>
          ) : null}
        </div>

        {micDevices.length > 0 ? (
          <div className="max-w-sm space-y-1">
            <label
              htmlFor={micSelectId}
              className="block text-xs font-medium text-muted"
            >
              Input device
            </label>
            <div className="relative">
              <select
                id={micSelectId}
                value={selectedMicId}
                onChange={(e) => {
                  const nextId = e.target.value;
                  setSelectedMicId(nextId);
                  if (isMicTesting) {
                    void startMicTest(nextId);
                  }
                }}
                className="keyboard-focus w-full appearance-none rounded-lg border border-field-border bg-background py-2 pl-3 pr-9 text-sm text-foreground"
              >
                <option value="">System default microphone</option>
                {micDevices.map((device) => (
                  <option key={device.deviceId} value={device.deviceId}>
                    {device.label}
                  </option>
                ))}
              </select>
              <svg
                aria-hidden="true"
                viewBox="0 0 16 16"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.75"
                className="pointer-events-none absolute right-3 top-1/2 size-4 -translate-y-1/2 text-muted"
              >
                <path
                  d="M4 6.25L8 10.25L12 6.25"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </svg>
            </div>
          </div>
        ) : null}

        <div className="space-y-2">
          <div
            role="meter"
            aria-label="Microphone input level"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={micLevel}
            className="h-2 w-full overflow-hidden rounded-full bg-surface-secondary"
          >
            <div
              className="h-full bg-foreground transition-[width] duration-75"
              style={{ width: `${micLevel}%` }}
            />
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <Button
              size="sm"
              variant="secondary"
              onPress={() => {
                if (isMicTesting) {
                  stopMicTest();
                } else {
                  void startMicTest();
                }
              }}
            >
              {isMicTesting ? "Stop mic test" : "Test microphone"}
            </Button>
            <span aria-live="polite" className="text-xs text-muted">
              {isMicTesting
                ? micDetectedVoice
                  ? "Picking up your voice."
                  : "Listening — say something to check the level."
                : micDetectedVoice
                  ? "Microphone check complete."
                  : "Not testing yet."}
            </span>
          </div>
        </div>

        {micError ? (
          <Alert status="danger" role="alert">
            <Alert.Indicator />
            <Alert.Content>
              <Alert.Title>Microphone check failed</Alert.Title>
              <Alert.Description>{micError}</Alert.Description>
            </Alert.Content>
          </Alert>
        ) : null}
      </section>

      <section
        aria-labelledby="speaker-heading"
        className="space-y-3 border-t border-separator pt-6"
      >
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div>
            <h2
              id="speaker-heading"
              className="text-base font-semibold tracking-tight"
            >
              Speaker
            </h2>
            <p className="mt-0.5 text-sm text-muted">
              Play a short test chime to confirm your audio output works.
            </p>
          </div>
          {speakerVerified ? (
            <span className="text-xs font-medium text-success">
              Speaker verified
            </span>
          ) : null}
        </div>

        {speakerDevices.length > 0 ? (
          <div className="max-w-sm space-y-1">
            <label
              htmlFor={speakerSelectId}
              className="block text-xs font-medium text-muted"
            >
              Output device
            </label>
            <div className="relative">
              <select
                id={speakerSelectId}
                value={selectedSpeakerId}
                onChange={(e) => setSelectedSpeakerId(e.target.value)}
                className="keyboard-focus w-full appearance-none rounded-lg border border-field-border bg-background py-2 pl-3 pr-9 text-sm text-foreground"
              >
                <option value="">System default speaker</option>
                {speakerDevices.map((device) => (
                  <option key={device.deviceId} value={device.deviceId}>
                    {device.label}
                  </option>
                ))}
              </select>
              <svg
                aria-hidden="true"
                viewBox="0 0 16 16"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.75"
                className="pointer-events-none absolute right-3 top-1/2 size-4 -translate-y-1/2 text-muted"
              >
                <path
                  d="M4 6.25L8 10.25L12 6.25"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
              </svg>
            </div>
          </div>
        ) : null}

        <div className="flex flex-wrap items-center gap-3">
          <Button
            size="sm"
            variant="secondary"
            isPending={isPlayingSpeaker}
            onPress={() => void playSpeakerTest()}
          >
            {({ isPending }) => (
              <>
                {isPending ? <InlineSpinner /> : null}
                {isPending ? "Playing chime…" : "Play test sound"}
              </>
            )}
          </Button>

          {speakerPlayed && !speakerVerified ? (
            <Button
              size="sm"
              variant="outline"
              onPress={() => setSpeakerVerified(true)}
              className="border-border bg-background text-foreground hover:bg-surface-secondary"
            >
              Yes, I heard it
            </Button>
          ) : null}

          <span aria-live="polite" className="text-xs text-muted">
            {speakerVerified
              ? "Audio output confirmed."
              : speakerPlayed
                ? "Did you hear the two-note chime?"
                : "Click to test your speakers or headphones."}
          </span>
        </div>

        {speakerError ? (
          <Alert status="danger" role="alert">
            <Alert.Indicator />
            <Alert.Content>
              <Alert.Title>Speaker check failed</Alert.Title>
              <Alert.Description>{speakerError}</Alert.Description>
            </Alert.Content>
          </Alert>
        ) : null}
      </section>

      {startError ? (
        <Alert status="danger" role="alert">
          <Alert.Indicator />
          <Alert.Content>
            <Alert.Title>Could not start interview</Alert.Title>
            <Alert.Description>{startError}</Alert.Description>
          </Alert.Content>
        </Alert>
      ) : null}

      <div className="flex flex-col-reverse gap-3 border-t border-separator pt-5 sm:flex-row sm:items-center sm:justify-between">
        <Link
          href={backToJobHref}
          className="keyboard-focus inline-flex min-h-9 items-center gap-1 self-start rounded-md text-sm text-muted transition-colors hover:text-foreground"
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
          Back to job description
        </Link>

        <Button
          variant="primary"
          size="md"
          isPending={createInterviewMutation.isPending}
          isDisabled={createInterviewMutation.isPending}
          onPress={() => {
            setStartError(null);
            createInterviewMutation.mutate();
          }}
          className="font-medium"
        >
          {({ isPending }) => (
            <>
              {isPending ? <InlineSpinner /> : null}
              {isPending ? "Starting interview…" : "Start interview"}
            </>
          )}
        </Button>
      </div>
    </div>
  );
}
