import { AppShellSkeleton } from "@/components/app-shell";
import { Skeleton } from "@heroui/react";

export default function InterviewReportLoading() {
  return (
    <AppShellSkeleton label="Loading interview report">
      <div className="space-y-6">
        <div className="space-y-2 border-b border-separator pb-6">
          <Skeleton className="h-4 w-32 rounded-md" />
          <Skeleton className="h-7 w-72 rounded-md" />
          <Skeleton className="h-4 w-48 rounded-md" />
        </div>
        <div className="grid grid-cols-1 gap-8 lg:grid-cols-12 lg:gap-10">
          <div className="space-y-6 lg:col-span-7">
            <Skeleton className="h-32 w-full rounded-md" />
            <Skeleton className="h-24 w-full rounded-md" />
            <Skeleton className="h-48 w-full rounded-md" />
          </div>
          <div className="lg:col-span-5 lg:border-l lg:border-separator lg:pl-8">
            <Skeleton className="h-[30rem] w-full rounded-md" />
          </div>
        </div>
      </div>
    </AppShellSkeleton>
  );
}
