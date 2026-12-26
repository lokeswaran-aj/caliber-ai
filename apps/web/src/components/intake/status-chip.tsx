"use client";

import { InlineSpinner } from "@/components/inline-spinner";
import type { IntakeStatus } from "@/lib/intake-api";
import { Chip } from "@heroui/react";

interface StatusConfig {
  label: string;
  color: "default" | "accent" | "success" | "warning" | "danger";
  spinning?: boolean;
}

const STATUS_MAP: Record<string, StatusConfig> = {
  queued: {
    label: "Queued",
    color: "warning",
    spinning: true,
  },
  processing: {
    label: "Extracting…",
    color: "accent",
    spinning: true,
  },
  generating_plan: {
    label: "Building plan…",
    color: "accent",
    spinning: true,
  },
  ready: {
    label: "Ready",
    color: "success",
  },
  in_progress: {
    label: "In Progress",
    color: "accent",
  },
  completed: {
    label: "Completed",
    color: "success",
  },
  failed: {
    label: "Failed",
    color: "danger",
  },
};

export interface StatusChipProps {
  status: IntakeStatus | string;
  size?: "sm" | "md" | "lg";
}

export function StatusChip({ status, size = "sm" }: StatusChipProps) {
  const config = STATUS_MAP[status] ?? {
    label: status,
    color: "default" as const,
  };

  return (
    <Chip color={config.color} variant="soft" size={size}>
      {config.spinning ? <InlineSpinner className="size-3" /> : null}
      <Chip.Label>{config.label}</Chip.Label>
    </Chip>
  );
}
