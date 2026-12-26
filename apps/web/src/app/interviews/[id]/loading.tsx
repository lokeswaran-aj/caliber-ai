import { Skeleton } from "@heroui/react";

export default function InterviewPlanLoading() {
  return (
    <div className="flex min-h-dvh flex-col bg-background">
      <div className="h-14 border-b border-separator bg-surface" />
      <main
        id="main-content"
        tabIndex={-1}
        role="status"
        aria-busy="true"
        aria-label="Loading interview plan"
        className="mx-auto flex w-full max-w-6xl flex-1 flex-col gap-6 px-4 py-8 focus:outline-none sm:px-6 sm:py-10"
      >
        <div className="space-y-2 border-b border-separator pb-6">
          <Skeleton className="h-8 w-72 max-w-full rounded-lg" />
          <Skeleton className="h-4 w-48 rounded-md" />
        </div>
        <div className="space-y-3">
          <Skeleton className="h-4 w-32 rounded-md" />
          <Skeleton className="h-2.5 w-full rounded-full" />
        </div>
        <div className="grid grid-cols-1 gap-8 border-t border-separator pt-8 md:grid-cols-2">
          <Skeleton className="h-24 w-full rounded-md" />
          <Skeleton className="h-24 w-full rounded-md" />
        </div>
        <div className="space-y-4 border-t border-separator pt-8">
          <Skeleton className="h-6 w-44 rounded-md" />
          <Skeleton className="h-32 w-full rounded-md" />
        </div>
      </main>
    </div>
  );
}
