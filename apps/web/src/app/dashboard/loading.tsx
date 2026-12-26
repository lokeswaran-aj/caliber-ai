import { AppShellSkeleton } from "@/components/app-shell";
import { Skeleton } from "@heroui/react";

export default function DashboardLoading() {
  return (
    <AppShellSkeleton label="Loading dashboard">
      <Skeleton className="h-7 w-44 rounded-md" />
      <div className="mt-6 max-w-2xl border-t border-separator pt-6">
        <Skeleton className="h-64 w-full rounded-md" />
      </div>
      <Skeleton className="mt-10 h-32 w-full rounded-md" />
    </AppShellSkeleton>
  );
}
