"use client";

import type { AudioDeviceOption } from "@/hooks/use-audio-devices";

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
  return (
    <label className="block space-y-1.5 text-xs font-medium text-muted">
      <span>{label}</span>
      <div className="relative">
        <select
          value={value}
          onChange={(e) => onChange(e.target.value)}
          disabled={disabled}
          className={`w-full appearance-none truncate border border-separator text-sm text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-60 ${
            compact
              ? "h-9 rounded-lg bg-surface-secondary/50 pl-3 pr-9"
              : "h-10 rounded-xl bg-surface pl-3 pr-9"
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
          className="pointer-events-none absolute right-3 top-1/2 size-4 -translate-y-1/2 text-muted"
        >
          <path
            d="M4.25 6.25L8 10L11.75 6.25"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </div>
    </label>
  );
}
