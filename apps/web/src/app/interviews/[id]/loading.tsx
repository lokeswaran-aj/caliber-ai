import { AppShellSkeleton } from "@/components/app-shell";
import { PlanSkeleton } from "./plan-skeleton";

export default function InterviewPlanLoading() {
  return (
    <AppShellSkeleton label="Loading interview plan">
      <PlanSkeleton />
    </AppShellSkeleton>
  );
}
