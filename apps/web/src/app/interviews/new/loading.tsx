import { AppShellSkeleton } from "@/components/app-shell";
import { Skeleton } from "@heroui/react";

export default function NewInterviewLoading() {
  return (
    <AppShellSkeleton label="Loading job description step">
      <div className="max-w-2xl space-y-6">
        <Skeleton className="h-4 w-48 rounded-md" />
        <Skeleton className="h-7 w-56 rounded-md" />
        <Skeleton className="h-14 w-full rounded-md" />
        <Skeleton className="h-60 w-full rounded-md" />
      </div>
    </AppShellSkeleton>
  );
}
