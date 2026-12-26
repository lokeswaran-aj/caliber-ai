"use client";

import { Button } from "@heroui/react";

/**
 * Interviewer nudges, handed out one at a time. The button stays mounted at
 * every step so keyboard focus is never dropped.
 */
export function Nudges({
  nudges,
  shown,
  onShownChange,
}: {
  nudges: readonly string[];
  shown: number;
  onShownChange: (shown: number) => void;
}) {
  if (nudges.length === 0) {
    return null;
  }

  const allShown = shown >= nudges.length;

  return (
    <div>
      <ol aria-live="polite" className="space-y-2.5">
        {nudges.slice(0, shown).map((nudge, index) => (
          <li
            key={index}
            className="animate-uncover border-l-2 border-foreground/25 py-0.5 pl-3.5 text-sm text-pretty text-foreground"
          >
            {nudge}
          </li>
        ))}
      </ol>
      <Button
        size="sm"
        variant="secondary"
        className={shown > 0 ? "mt-3" : ""}
        onPress={() => onShownChange(allShown ? 0 : shown + 1)}
      >
        {allShown
          ? "Put the nudges away"
          : shown === 0
            ? "Give me a nudge"
            : "Another nudge"}
      </Button>
    </div>
  );
}
