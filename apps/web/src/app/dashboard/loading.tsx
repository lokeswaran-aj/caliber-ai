import { Skeleton } from "@heroui/react";

export default function DashboardLoading() {
  return (
    <div className="flex min-h-dvh flex-col bg-background">
      <div className="h-14 border-b border-separator bg-surface" />
      <main
        id="main-content"
        tabIndex={-1}
        role="status"
        aria-busy="true"
        aria-label="Loading workspace"
        className="mx-auto flex w-full max-w-6xl flex-1 flex-col gap-6 px-4 py-8 focus:outline-none sm:px-6 sm:py-10"
      >
        <div className="flex flex-col gap-4 border-b border-separator pb-6 sm:flex-row sm:items-end sm:justify-between">
          <div className="space-y-2">
            <Skeleton className="h-8 w-56 max-w-full rounded-lg" />
            <Skeleton className="h-4 w-72 max-w-full rounded-md" />
          </div>
          <Skeleton className="h-10 w-36 rounded-lg" />
        </div>
        <div className="space-y-4">
          <Skeleton className="h-5 w-36 rounded-md" />
          <div className="divide-y divide-separator border-y border-separator">
            <div className="py-4">
              <Skeleton className="h-10 w-full rounded-md" />
            </div>
            <div className="py-4">
              <Skeleton className="h-10 w-full rounded-md" />
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}
