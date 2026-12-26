import { AppShellSkeleton } from "@/components/app-shell";
import { Skeleton } from "@heroui/react";

export default function InterviewRoomLoading() {
  return (
    <AppShellSkeleton label="Loading interview room">
      <div className="space-y-6">
        <div className="space-y-2">
          <Skeleton className="h-4 w-32 rounded-md" />
          <Skeleton className="h-7 w-72 rounded-md" />
          <Skeleton className="h-4 w-48 rounded-md" />
        </div>
        <div className="grid grid-cols-1 gap-8 border-t border-separator pt-6 lg:grid-cols-12">
          <div className="space-y-4 lg:col-span-7">
            <Skeleton className="h-24 w-full rounded-lg" />
            <Skeleton className="h-12 w-full rounded-lg" />
          </div>
          <div className="space-y-4 lg:col-span-5">
            <Skeleton className="h-36 w-full rounded-lg" />
            <Skeleton className="h-10 w-full rounded-lg" />
          </div>
        </div>
      </div>
    </AppShellSkeleton>
  );
}
