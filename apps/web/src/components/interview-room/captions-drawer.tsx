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
  const scrollRef = useRef<HTMLDivElement | null>(null);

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
    const el = scrollRef.current;
    if (!el) {
      return;
    }
    if (typeof el.scrollTo === "function") {
      el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
    } else {
      el.scrollTop = el.scrollHeight;
    }
  }, [items.length, lastCaptionText]);

  return (
    <aside
      aria-label="Live captions"
      className="flex h-64 min-h-0 w-full shrink-0 flex-col border-t border-separator bg-background lg:h-full lg:w-88 lg:border-l lg:border-t-0"
    >
      <div className="flex h-14 shrink-0 items-center justify-between gap-2 border-b border-separator px-4">
        <h2 className="text-sm font-semibold tracking-tight text-foreground">
          Live captions
        </h2>
        <Button size="sm" variant="ghost" onPress={onClose}>
          Hide
        </Button>
      </div>

      <div
        ref={scrollRef}
        className="min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-4"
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
                className={`text-xs font-medium ${
                  item.speaker === "You" ? "text-foreground" : "text-muted"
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
      </div>
    </aside>
  );
}
