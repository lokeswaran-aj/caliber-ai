import { Skeleton } from "@heroui/react";

export default function NewInterviewLoading() {
  return (
    <div className="flex min-h-dvh flex-col bg-background">
      <div className="h-14 border-b border-separator bg-surface" />
      <main
        id="main-content"
        tabIndex={-1}
        role="status"
        aria-busy="true"
        aria-label="Loading interview setup"
        className="mx-auto flex w-full max-w-6xl flex-1 flex-col gap-6 px-4 py-8 focus:outline-none sm:px-6 sm:py-10"
      >
        <div className="space-y-2 border-b border-separator pb-6">
          <Skeleton className="h-8 w-64 rounded-lg" />
          <Skeleton className="h-4 w-96 max-w-full rounded-md" />
        </div>
        <div className="border-b border-separator pb-6">
          <Skeleton className="h-10 w-full rounded-lg" />
        </div>
        <div className="grid grid-cols-1 gap-10 lg:grid-cols-12 lg:gap-12">
          <div className="space-y-10 lg:col-span-7">
            <Skeleton className="h-64 w-full rounded-lg" />
            <Skeleton className="h-64 w-full rounded-lg" />
          </div>
          <div className="lg:col-span-5 lg:border-l lg:border-separator lg:pl-10">
            <Skeleton className="h-64 w-full rounded-lg" />
          </div>
        </div>
      </main>
    </div>
  );
}
