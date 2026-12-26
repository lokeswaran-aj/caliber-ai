"use client";

import type { AudioDeviceOption } from "@/hooks/use-audio-devices";
import { useId } from "react";

export interface AudioDeviceSelectProps {
  label: string;
  value: string;
  options: AudioDeviceOption[];
  emptyLabel: string;
  disabled?: boolean;
  compact?: boolean;
  onChange: (deviceId: string) => void;
}

export function AudioDeviceSelect({
  label,
  value,
  options,
  emptyLabel,
  disabled = false,
  compact = false,
  onChange,
}: AudioDeviceSelectProps) {
  const selectId = useId();

  return (
    <div className="space-y-1">
      <label
        htmlFor={selectId}
        className="block text-xs font-medium text-muted"
      >
        {label}
      </label>
      <div className="relative">
        <select
          id={selectId}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          disabled={disabled}
          className={`keyboard-focus w-full appearance-none truncate rounded-lg border border-field-border bg-background pl-3 pr-9 text-sm text-foreground disabled:opacity-60 ${
            compact ? "h-9" : "h-10"
          }`}
        >
          {options.length === 0 ? (
            <option value="">{emptyLabel}</option>
          ) : (
            options.map((opt) => (
              <option key={opt.deviceId} value={opt.deviceId}>
                {opt.label}
              </option>
            ))
          )}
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
  );
}
