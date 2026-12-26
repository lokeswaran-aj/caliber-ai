"use client";

import type { useTranscriptions } from "@livekit/components-react";
import { Button } from "@heroui/react";
import { useEffect, useMemo, useRef } from "react";

type TranscriptionStream = ReturnType<typeof useTranscriptions>[number];

export interface CaptionsDrawerProps {
  transcriptions: TranscriptionStream[];
  localIdentity: string;
  onClose: () => void;
}

interface CaptionItem {
  id: string;
  speaker: "You" | "Interviewer";
  text: string;
  timestamp: number;
}

export function CaptionsDrawer({
  transcriptions,
  localIdentity,
  onClose,
}: CaptionsDrawerProps) {
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const items = useMemo<CaptionItem[]>(() => {
    const merged = new Map<string, CaptionItem>();
    for (const entry of transcriptions) {
      const text = entry.text.trim();
      if (!text) {
        continue;
      }
      const attrs = entry.streamInfo.attributes ?? {};
      const segId = attrs["lk.segment_id"] || entry.streamInfo.id;
      const isCandidate =
        Boolean(localIdentity) &&
        entry.participantInfo.identity === localIdentity;
      const existing = merged.get(segId);
      merged.set(segId, {
        id: segId,
        speaker: isCandidate ? "You" : "Interviewer",
        text,
        timestamp: existing?.timestamp ?? entry.streamInfo.timestamp,
      });
    }
    return Array.from(merged.values()).sort(
      (a, b) => a.timestamp - b.timestamp,
    );
  }, [localIdentity, transcriptions]);

  const lastCaptionText = items[items.length - 1]?.text ?? "";

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [items.length, lastCaptionText]);

  return (
    <aside
      aria-label="Live captions"
      className="flex h-64 w-full shrink-0 flex-col border-t border-separator bg-surface lg:h-auto lg:w-88 lg:border-l lg:border-t-0"
    >
      <div className="flex items-center justify-between gap-2 border-b border-separator px-4 py-3">
        <div>
          <h2 className="text-sm font-semibold text-foreground">
            Live Captions
          </h2>
          <p className="text-xs text-muted">
            Real-time speech transcription
          </p>
        </div>
        <Button size="sm" variant="ghost" onPress={onClose}>
          Hide
        </Button>
      </div>

      <div
        className="flex-1 space-y-3 overflow-y-auto px-4 py-3"
        role="log"
        aria-live="polite"
      >
        {items.length === 0 ? (
          <p className="py-6 text-center text-xs text-muted">
            Captions will appear here as you and the interviewer speak.
          </p>
        ) : (
          items.map((item) => (
            <div key={item.id} className="space-y-0.5">
              <p
                className={`text-[11px] font-semibold uppercase tracking-wider ${
                  item.speaker === "You" ? "text-accent" : "text-muted"
                }`}
              >
                {item.speaker}
              </p>
              <p className="text-sm leading-relaxed text-foreground">
                {item.text}
              </p>
            </div>
          ))
        )}
        <div ref={bottomRef} />
      </div>
    </aside>
  );
}
