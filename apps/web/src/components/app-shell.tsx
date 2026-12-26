import { SignOutButton } from "@/app/dashboard/sign-out-button";
import { BrandMark } from "@/components/brand-mark";
import Link from "next/link";
import type { ReactNode } from "react";

export type AppNavItem = "dashboard" | "new" | "plan";

interface AppShellProps {
  user: {
    name: string;
    email: string;
  };
  activeNav: AppNavItem;
  children: ReactNode;
}

const NAV_LINKS: Array<{
  id: Exclude<AppNavItem, "plan">;
  href: string;
  label: string;
  mobileLabel: string;
}> = [
  { id: "dashboard", href: "/dashboard", label: "Interviews", mobileLabel: "Interviews" },
  { id: "new", href: "/interviews/new", label: "New Interview", mobileLabel: "New" },
];

function getInitials(name: string, email: string): string {
  const source = name.trim() || email.trim();
  const parts = source.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  }
  return source.slice(0, 2).toUpperCase();
}

/**
 * Shared authenticated workspace shell used across /dashboard, /interviews/new,
 * and /interviews/[id]. Keeps navigation mobile-safe (no wrap/overflow at 375px)
 * with explicit aria-current states and a clean account cluster.
 */
export function AppShell({ user, activeNav, children }: AppShellProps) {
  const initials = getInitials(user.name, user.email);

  return (
    <div className="flex min-h-dvh flex-col bg-background">
      <header className="sticky top-0 z-20 border-b border-separator bg-surface">
        <div className="mx-auto flex w-full max-w-6xl items-center justify-between gap-2 px-4 py-3 sm:gap-4 sm:px-6">
          <div className="flex min-w-0 items-center gap-3 sm:gap-7">
            <BrandMark href="/dashboard" compactOnMobile />
            <nav
              aria-label="Primary"
              className="flex items-center gap-1 sm:gap-1.5"
            >
              {NAV_LINKS.map((item) => {
                const isActive = activeNav === item.id;
                return (
                  <Link
                    key={item.id}
                    href={item.href}
                    aria-current={isActive ? "page" : undefined}
                    className={`whitespace-nowrap rounded-lg px-2.5 py-1.5 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus focus-visible:ring-offset-2 sm:px-3 ${
                      isActive
                        ? "bg-surface-secondary text-foreground"
                        : "text-muted hover:text-foreground"
                    }`}
                  >
                    <span className="sm:hidden">{item.mobileLabel}</span>
                    <span className="hidden sm:inline">{item.label}</span>
                  </Link>
                );
              })}
            </nav>
          </div>

          <div className="flex shrink-0 items-center gap-2.5 sm:gap-3">
            <div className="hidden items-center gap-2 md:flex">
              <span
                aria-hidden="true"
                className="flex size-7 items-center justify-center rounded-full border border-border bg-surface-secondary text-xs font-semibold text-foreground"
              >
                {initials}
              </span>
              <span className="max-w-44 truncate text-sm text-muted">
                {user.email}
              </span>
            </div>
            <SignOutButton />
          </div>
        </div>
      </header>

      <main
        id="main-content"
        tabIndex={-1}
        className="mx-auto flex w-full max-w-6xl flex-1 flex-col px-4 py-8 focus:outline-none sm:px-6 sm:py-10"
      >
        {children}
      </main>
    </div>
  );
}
