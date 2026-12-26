import { BrandMark } from "@/components/brand-mark";
import { HotSeatSidePhoto } from "@/components/hot-seat-photo";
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
    <div className="flex min-h-dvh flex-col bg-background lg:grid lg:grid-cols-2">
      <div className="relative h-32 shrink-0 overflow-hidden bg-sky lg:h-auto">
        <HotSeatSidePhoto />
        <div className="absolute left-4 top-3 sm:left-6 lg:left-10 lg:top-8">
          <BrandMark />
        </div>
        <p className="type-display absolute left-10 top-28 hidden max-w-[11ch] text-6xl xl:text-7xl lg:block">
          Take the hot seat before it counts.
        </p>
      </div>

      <main
        id="main-content"
        tabIndex={-1}
        className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center px-4 py-10 focus:outline-none sm:px-0"
      >
        <h1 className="type-display text-3xl">{title}</h1>
        <p className="mt-2 text-pretty text-muted">{description}</p>

        <div className="mt-8">{children}</div>

        <p className="mt-6 text-sm text-muted">
          {footerPrompt}{" "}
          <Link
            href={footerLinkHref}
            className="keyboard-focus text-link inline-flex min-h-6 items-center rounded-sm font-medium text-foreground"
          >
            {footerLinkLabel}
          </Link>
        </p>
      </main>
    </div>
  );
}
