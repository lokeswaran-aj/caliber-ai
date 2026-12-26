"use client";

import { BrandMark } from "@/components/brand-mark";
import { Button } from "@heroui/react";
import { buttonVariants } from "@heroui/styles";
import Link from "next/link";
import { useEffect } from "react";

interface RootErrorProps {
  error: Error & { digest?: string };
  retry: () => void;
}

export default function RootError({ error, retry }: RootErrorProps) {
  useEffect(() => {
    console.error("Unhandled route error:", error);
  }, [error]);

  return (
    <div className="flex min-h-dvh flex-col bg-background">
      <header className="border-b border-separator bg-surface">
        <div className="mx-auto flex w-full max-w-6xl items-center justify-between px-4 py-3.5 sm:px-6">
          <BrandMark />
        </div>
      </header>

      <main
        id="main-content"
        tabIndex={-1}
        className="mx-auto flex w-full max-w-md flex-1 flex-col justify-center px-4 py-12 focus:outline-none sm:px-6"
      >
        <div className="space-y-6">
          <div className="space-y-1.5">
            <h1 className="text-balance text-2xl font-semibold tracking-tight text-foreground">
              Something went wrong
            </h1>
            <p role="alert" className="text-sm leading-relaxed text-muted">
              We hit a temporary problem loading this page. Try again in a
              moment, or return home.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <Button variant="primary" className="rounded-lg" onPress={retry}>
              Try again
            </Button>
            <Link
              href="/"
              className={`${buttonVariants({ variant: "outline" })} rounded-lg`}
            >
              Back to home
            </Link>
          </div>
        </div>
      </main>
    </div>
  );
}
