import { BrandMark } from "@/components/brand-mark";
import Link from "next/link";
import type { ReactNode } from "react";

interface AuthShellProps {
  title: string;
  description: string;
  footerPrompt: string;
  footerLinkLabel: string;
  footerLinkHref: string;
  children: ReactNode;
}

export function AuthShell({
  title,
  description,
  footerPrompt,
  footerLinkLabel,
  footerLinkHref,
  children,
}: AuthShellProps) {
  return (
    <div className="flex min-h-dvh flex-col bg-background lg:grid lg:grid-cols-12">
      <aside className="hidden border-r border-studio-border bg-studio p-10 text-studio-foreground lg:col-span-5 lg:flex lg:flex-col lg:justify-between">
        <BrandMark inverted />

        <div className="space-y-8">
          <p className="text-2xl font-semibold leading-snug tracking-tight text-studio-foreground">
            Real technical depth, anchored in the systems you actually shipped.
          </p>

          <div className="space-y-3 border-t border-studio-border pt-6">
            <div className="flex items-center justify-between font-mono text-[11px] tabular-nums text-studio-muted">
              <span>Round pacing</span>
              <span>15 min &middot; 3 topics</span>
            </div>
            <div
              aria-hidden="true"
              className="flex h-1.5 w-full overflow-hidden rounded-full bg-studio-elevated"
            >
              <span className="w-[38%] bg-studio-signal" />
              <span className="w-[36%] border-l border-studio bg-studio-foreground/35" />
              <span className="w-[26%] border-l border-studio bg-studio-amber/80" />
            </div>
            <p className="text-xs leading-relaxed text-studio-muted">
              Every interview brief maps your resume projects against role
              requirements—complete with tailored probes and progressive hints.
            </p>
          </div>
        </div>

        <p className="text-xs text-studio-muted">
          Your uploaded resumes and job descriptions remain private to your
          account and can be deleted anytime.
        </p>
      </aside>

      <div className="flex flex-1 flex-col lg:col-span-7">
        <header className="mx-auto flex w-full max-w-xl items-center justify-between gap-4 px-4 py-5 sm:px-6 lg:max-w-none lg:justify-end lg:px-10">
          <div className="lg:hidden">
            <BrandMark />
          </div>
          <Link
            href="/"
            className="rounded-md px-2 py-1 text-sm font-medium text-muted transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
          >
            Back to home
          </Link>
        </header>

        <main
          id="main-content"
          tabIndex={-1}
          className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center px-4 pb-16 pt-2 focus:outline-none sm:px-0"
        >
          <div className="mb-7 space-y-1.5">
            <h1 className="text-balance text-2xl font-semibold tracking-tight text-foreground">
              {title}
            </h1>
            <p className="text-sm text-muted">{description}</p>
          </div>

          {children}

          <div className="mt-7 border-t border-separator pt-5 text-sm text-muted">
            <span>{footerPrompt}</span>
            <Link
              href={footerLinkHref}
              className="ml-1.5 rounded-sm font-medium text-foreground underline underline-offset-4 transition-colors hover:text-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
            >
              {footerLinkLabel}
            </Link>
          </div>
        </main>
      </div>
    </div>
  );
}
