"use client";

import { getApiErrorMessage } from "@/lib/api-client";
import {
  applyDemoPreset,
  type ApplyDemoPresetResponse,
  intakeQueryKeys,
  listDemoPresets,
} from "@/lib/intake-api";
import { Alert, Button, Card, Chip, Skeleton, Spinner } from "@heroui/react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

export interface DemoPresetBarProps {
  onApplied: (result: ApplyDemoPresetResponse) => void;
}

export function DemoPresetBar({ onApplied }: DemoPresetBarProps) {
  const queryClient = useQueryClient();
  const [activePresetId, setActivePresetId] = useState<string | null>(null);
  const [applyError, setApplyError] = useState<string | null>(null);

  const presetsQuery = useQuery({
    queryKey: intakeQueryKeys.demoPresets(),
    queryFn: ({ signal }) => listDemoPresets(signal),
  });

  const applyMutation = useMutation({
    mutationFn: async (presetId: string) => {
      setActivePresetId(presetId);
      setApplyError(null);
      return applyDemoPreset(presetId);
    },
    onSuccess: (result) => {
      setActivePresetId(null);
      queryClient.setQueryData(
        intakeQueryKeys.resume(result.resume.id),
        result.resume,
      );
      queryClient.setQueryData(
        intakeQueryKeys.jobDescription(result.job_description.id),
        result.job_description,
      );
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.resumes(),
      });
      void queryClient.invalidateQueries({
        queryKey: intakeQueryKeys.jobDescriptions(),
      });
      onApplied(result);
    },
    onError: (err) => {
      setActivePresetId(null);
      setApplyError(getApiErrorMessage(err));
    },
  });

  const presets = presetsQuery.data ?? [];

  return (
    <Card variant="secondary">
      <Card.Header className="flex-row flex-wrap items-center justify-between gap-2">
        <div>
          <Card.Title>Quick Demo Fill</Card.Title>
          <Card.Description>
            Try the full pipeline immediately with a realistic pre-extracted
            Resume &amp; Job Description pair
          </Card.Description>
        </div>
        <Chip color="accent" variant="soft" size="sm">
          Instant setup
        </Chip>
      </Card.Header>

      <Card.Content className="space-y-3">
        {presetsQuery.isPending ? (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Skeleton className="h-16 w-full rounded-xl" />
            <Skeleton className="h-16 w-full rounded-xl" />
          </div>
        ) : presetsQuery.isError ? (
          <Alert status="danger" role="alert">
            <Alert.Indicator />
            <Alert.Content>
              <Alert.Title>Could not load demo presets</Alert.Title>
              <Alert.Description>
                {getApiErrorMessage(presetsQuery.error)}
              </Alert.Description>
            </Alert.Content>
          </Alert>
        ) : (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {presets.map((preset) => {
              const isApplyingThis =
                applyMutation.isPending && activePresetId === preset.preset_id;
              return (
                <div
                  key={preset.preset_id}
                  className="flex flex-col justify-between gap-3 rounded-xl border border-separator bg-surface p-3.5"
                >
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <p className="text-sm font-semibold text-foreground">
                        {preset.label}
                      </p>
                      <span className="text-xs text-muted">
                        {preset.company_name}
                      </span>
                    </div>
                    <p className="mt-1 text-xs leading-relaxed text-muted">
                      {preset.description}
                    </p>
                  </div>
                  <div className="flex justify-end">
                    <Button
                      size="sm"
                      variant="secondary"
                      isPending={isApplyingThis}
                      isDisabled={applyMutation.isPending}
                      onPress={() => applyMutation.mutate(preset.preset_id)}
                    >
                      {({ isPending }) => (
                        <>
                          {isPending ? <Spinner color="current" size="sm" /> : null}
                          {isPending ? "Loading preset..." : `Use ${preset.label}`}
                        </>
                      )}
                    </Button>
                  </div>
                </div>
              );
            })}
          </div>
        )}

        {applyError ? (
          <Alert status="danger" role="alert">
            <Alert.Indicator />
            <Alert.Content>
              <Alert.Title>Could not apply demo preset</Alert.Title>
              <Alert.Description>{applyError}</Alert.Description>
            </Alert.Content>
          </Alert>
        ) : null}
      </Card.Content>
    </Card>
  );
}
