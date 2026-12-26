import { AppShellSkeleton } from "@/components/app-shell";
import { Skeleton } from "@heroui/react";

export default function NewInterviewResumeLoading() {
  return (
    <AppShellSkeleton label="Loading resume step">
      <div className="max-w-2xl space-y-6">
        <Skeleton className="h-4 w-48 rounded-md" />
        <Skeleton className="h-7 w-56 rounded-md" />
        <Skeleton className="h-44 w-full rounded-md" />
      </div>
    </AppShellSkeleton>
  );
}
