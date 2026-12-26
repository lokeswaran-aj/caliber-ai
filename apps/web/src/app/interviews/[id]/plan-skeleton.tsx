import { Skeleton } from "@heroui/react";

/** Matches the plan header, the round blocks and the first topic. */
export function PlanSkeleton() {
  return (
    <>
      <Skeleton className="mt-13 h-10 w-3/4 max-w-xl rounded-lg md:h-15" />
      <Skeleton className="mt-4 h-7 w-56 rounded-md" />
      <Skeleton className="mt-8 h-80 w-full rounded-xl md:h-44" />
      <div className="mt-16 grid gap-6 md:mt-24 md:grid-cols-12 md:gap-10">
        <Skeleton className="h-40 rounded-xl md:col-span-5" />
        <Skeleton className="h-60 rounded-2xl md:col-span-7" />
      </div>
    </>
  );
}
