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
    <section aria-labelledby="quick-start-heading">
      <div className="flex flex-wrap items-center gap-x-2.5 gap-y-2">
        <span id="quick-start-heading" className="text-xs font-medium text-muted">
          Quick fill sample:
        </span>

        {presetsQuery.isPending ? (
          <div
            className="flex flex-wrap gap-2"
            role="status"
            aria-busy="true"
            aria-label="Loading sample roles"
          >
            <Skeleton className="h-8 w-44 rounded-lg" />
            <Skeleton className="h-8 w-44 rounded-lg" />
          </div>
        ) : presetsQuery.isError ? (
          <div className="flex items-center gap-2 text-xs">
            <span className="text-danger">Could not load samples.</span>
            <Button
              size="sm"
              variant="secondary"
              onPress={() => void presetsQuery.refetch()}
            >
              Try again
            </Button>
          </div>
        ) : (
          <div className="flex flex-wrap gap-2">
            {presets.map((preset) => {
              const isApplyingThis =
                applyMutation.isPending && activePresetId === preset.preset_id;
              const label = `${preset.label} at ${preset.company_name}`;
              return (
                <Button
                  key={preset.preset_id}
                  size="sm"
                  variant="secondary"
                  isPending={isApplyingThis}
                  isDisabled={applyMutation.isPending}
                  onPress={() =>
                    applyMutation.mutate({ id: preset.preset_id, label })
                  }
                  className="h-auto min-h-8 max-w-full whitespace-normal rounded-md px-2.5 py-1 text-left text-xs font-medium text-foreground"
                >
                  {({ isPending }) => (
                    <>
                      {isPending ? <InlineSpinner /> : null}
                      {isPending ? "Loading…" : label}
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
          className="mt-2 text-xs font-medium text-success"
        >
          Loaded {appliedLabel}. Click Next: Job description below to continue.
        </p>
      ) : null}

      {applyError ? (
        <div className="mt-2">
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
