"use client";

import type { MemoryFinding, MemoryResolution } from "@/lib/intake-api";

export interface MemoryUpdatesSectionProps {
  extractedMemories?: readonly MemoryFinding[];
  memoryResolutions?: readonly MemoryResolution[];
}

export function MemoryUpdatesSection({
  extractedMemories = [],
  memoryResolutions = [],
}: MemoryUpdatesSectionProps) {
  const resolved = memoryResolutions.filter((item) => item.resolved);
  const stillActive = memoryResolutions.filter((item) => !item.resolved);

  if (
    resolved.length === 0 &&
    stillActive.length === 0 &&
    extractedMemories.length === 0
  ) {
    return null;
  }

  return (
    <section
      aria-labelledby="memory-updates-heading"
      className="border-l-[3px] border-from-memory pl-4"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3
          id="memory-updates-heading"
          className="text-xs font-medium uppercase tracking-wider text-foreground"
        >
          Cross-interview memory updated
        </h3>
        <span className="text-xs text-muted">
          Carried into your next retake automatically
        </span>
      </div>

      <div className="mt-3.5 space-y-4 text-sm">
        {resolved.length > 0 ? (
          <div className="space-y-2">
            <h4 className="text-[11px] font-medium uppercase tracking-wider text-success">
              Mastered this round
            </h4>
            <ul className="space-y-2 leading-relaxed text-foreground">
              {resolved.map((item, idx) => (
                <li
                  key={`resolved-${item.memory_id ?? item.topic}-${idx}`}
                  className="flex items-start gap-2.5"
                >
                  <span
                    aria-hidden="true"
                    className="mt-0.5 shrink-0 font-mono text-xs font-semibold text-success"
                  >
                    ✓
                  </span>
                  <div>
                    <span className="font-medium text-foreground">
                      {item.topic}
                    </span>
                    <p className="text-xs text-muted">{item.evidence_note}</p>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        {stillActive.length > 0 ? (
          <div className="space-y-2">
            <h4 className="text-[11px] font-medium uppercase tracking-wider text-warning-soft-foreground">
              Still needs practice
            </h4>
            <ul className="space-y-2 leading-relaxed text-foreground">
              {stillActive.map((item, idx) => (
                <li
                  key={`active-${item.memory_id ?? item.topic}-${idx}`}
                  className="flex items-start gap-2.5"
                >
                  <span
                    aria-hidden="true"
                    className="mt-0.5 shrink-0 font-mono text-xs font-semibold text-warning-soft-foreground"
                  >
                    ↺
                  </span>
                  <div>
                    <span className="font-medium text-foreground">
                      {item.topic}
                    </span>
                    <p className="text-xs text-muted">{item.evidence_note}</p>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        {extractedMemories.length > 0 ? (
          <div className="space-y-2">
            <h4 className="text-[11px] font-medium uppercase tracking-wider text-muted">
              Saved to revisit next round
            </h4>
            <ul className="space-y-2.5 leading-relaxed text-foreground">
              {extractedMemories.map((item, idx) => (
                <li
                  key={`finding-${item.topic}-${idx}`}
                  className="flex items-start gap-2.5"
                >
                  <span
                    aria-hidden="true"
                    className="mt-1.5 size-1.5 shrink-0 rounded-full bg-from-memory"
                  />
                  <div className="min-w-0">
                    <span className="font-medium text-foreground">
                      {item.topic}
                    </span>
                    <p className="mt-0.5 text-xs leading-relaxed text-muted">
                      {item.past_mistake}
                    </p>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>
    </section>
  );
}
