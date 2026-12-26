import { SignOutButton } from "@/app/dashboard/sign-out-button";
import { BrandMark } from "@/components/brand-mark";
import type { ReactNode } from "react";

interface AppShellProps {
  user: {
    name: string;
    email: string;
  };
  children: ReactNode;
}

/** Page gutter and measure shared by the header, pages and their skeletons. */
export const APP_CONTAINER = "mx-auto w-full max-w-6xl px-4 sm:px-6";

/** Signed-in frame for /dashboard and /interviews/[id]. */
export function AppShell({ user, children }: AppShellProps) {
  return (
    <div className="dashboard-font flex min-h-dvh flex-col bg-background text-foreground">
      <header className="sticky top-0 z-20 border-b border-separator bg-background">
        <div
          className={`${APP_CONTAINER} flex h-14 items-center justify-between gap-3`}
        >
          <BrandMark href="/dashboard" plain />

          <div className="flex shrink-0 items-center gap-3">
            <span
              title={user.email}
              className="hidden max-w-48 truncate text-sm text-muted sm:block"
            >
              {user.name || user.email}
            </span>
            <SignOutButton />
          </div>
        </div>
      </header>

      <main
        id="main-content"
        tabIndex={-1}
        className={`${APP_CONTAINER} flex flex-1 flex-col py-6 focus:outline-none sm:py-8`}
      >
        {children}
      </main>
    </div>
  );
}

/** Same frame without data, so route skeletons do not shift when they resolve. */
export function AppShellSkeleton({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  return (
    <div className="dashboard-font flex min-h-dvh flex-col bg-background text-foreground">
      <div className="border-b border-separator">
        <div className={`${APP_CONTAINER} flex h-14 items-center`}>
          <BrandMark href="/dashboard" plain />
        </div>
      </div>
      <main
        id="main-content"
        tabIndex={-1}
        role="status"
        aria-busy="true"
        aria-label={label}
        className={`${APP_CONTAINER} flex flex-1 flex-col py-6 focus:outline-none sm:py-8`}
      >
        {children}
      </main>
    </div>
  );
}
