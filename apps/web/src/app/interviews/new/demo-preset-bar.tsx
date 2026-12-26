"use client";

import { InlineSpinner } from "@/components/inline-spinner";
import { getApiErrorMessage } from "@/lib/api-client";
import {
  applyDemoPreset,
  type ApplyDemoPresetResponse,
  intakeQueryKeys,
  listDemoPresets,
} from "@/lib/intake-api";
import { Alert, Button, Skeleton } from "@heroui/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

export interface DemoPresetBarProps {
  onApplied: (result: ApplyDemoPresetResponse) => void;
}

export function DemoPresetBar({ onApplied }: DemoPresetBarProps) {
  const queryClient = useQueryClient();
  const [applyError, setApplyError] = useState<string | null>(null);
  const [appliedLabel, setAppliedLabel] = useState<string | null>(null);

  const presetsQuery = useQuery({
    queryKey: intakeQueryKeys.demoPresets(),
    queryFn: ({ signal }) => listDemoPresets(signal),
  });

  const applyMutation = useMutation({
    mutationFn: async (preset: { id: string; label: string }) => {
      setApplyError(null);
      const response = await applyDemoPreset(preset.id);
      return { response, label: preset.label };
    },
    onSuccess: ({ response, label }) => {
      queryClient.setQueryData(
        intakeQueryKeys.resume(response.resume.id),
        response.resume,
      );
      queryClient.setQueryData(
        intakeQueryKeys.jobDescription(response.job_description.id),
        response.job_description,
      );
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.resumes(),
      });
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.jobDescriptions(),
      });
      setAppliedLabel(label);
      onApplied(response);
    },
    onError: (err) => {
      setApplyError(getApiErrorMessage(err));
    },
  });

  const presets = presetsQuery.data ?? [];
  const activePresetId = applyMutation.isPending
    ? (applyMutation.variables?.id ?? null)
    : null;

  return (
    <section
      aria-labelledby="quick-start-heading"
      className="border-b border-separator pb-6"
    >
      <div className="flex flex-col gap-3.5 xl:flex-row xl:items-center xl:justify-between">
        <div className="min-w-0">
          <h2
            id="quick-start-heading"
            className="text-sm font-semibold text-foreground"
          >
            Quick start with a sample role
          </h2>
          <p className="mt-0.5 text-xs text-muted">
            Pre-load a realistic resume and job description pair to try the
            planner immediately.
          </p>
        </div>

        {presetsQuery.isPending ? (
          <div
            className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:flex xl:shrink-0"
            role="status"
            aria-busy="true"
            aria-label="Loading sample roles"
          >
            <Skeleton className="h-9 w-full rounded-lg xl:w-52" />
            <Skeleton className="h-9 w-full rounded-lg xl:w-52" />
          </div>
        ) : presetsQuery.isError ? (
          <div className="flex items-center gap-2 xl:shrink-0">
            <span className="text-xs text-danger">
              Could not load sample roles.
            </span>
            <Button
              size="sm"
              variant="secondary"
              className="rounded-lg"
              onPress={() => void presetsQuery.refetch()}
            >
              Try again
            </Button>
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:flex xl:shrink-0 xl:items-center">
            {presets.map((preset) => {
              const isApplyingThis =
                applyMutation.isPending && activePresetId === preset.preset_id;
              return (
                <Button
                  key={preset.preset_id}
                  size="sm"
                  variant="secondary"
                  isPending={isApplyingThis}
                  isDisabled={applyMutation.isPending}
                  onPress={() =>
                    applyMutation.mutate({
                      id: preset.preset_id,
                      label: `${preset.label} (${preset.company_name})`,
                    })
                  }
                  className="rounded-lg border border-border bg-surface hover:bg-surface-secondary/70"
                >
                  {({ isPending }) => (
                    <>
                      {isPending ? <InlineSpinner /> : null}
                      {isPending
                        ? "Loading…"
                        : `${preset.label} · ${preset.company_name}`}
                    </>
                  )}
                </Button>
              );
            })}
          </div>
        )}
      </div>

      {appliedLabel ? (
        <p
          role="status"
          aria-live="polite"
          className="mt-3 border-t border-separator pt-2.5 text-xs font-medium text-accent-soft-foreground"
        >
          Loaded {appliedLabel}. Both inputs are ready in the session summary.
        </p>
      ) : null}

      {applyError ? (
        <div className="mt-3">
          <Alert status="danger" role="alert">
            <Alert.Indicator />
            <Alert.Content>
              <Alert.Title>Could not load sample role</Alert.Title>
              <Alert.Description>{applyError}</Alert.Description>
            </Alert.Content>
          </Alert>
        </div>
      ) : null}
    </section>
  );
}
