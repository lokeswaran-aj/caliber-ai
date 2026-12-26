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
      <header className="mx-auto flex h-20 w-full max-w-6xl items-center px-4 sm:px-6">
        <BrandMark />
      </header>

      <main
        id="main-content"
        tabIndex={-1}
        className="mx-auto w-full max-w-6xl flex-1 px-4 pt-[14vh] focus:outline-none sm:px-6"
      >
        <h1 className="type-display max-w-[14ch] text-5xl md:text-7xl">
          That page fell over.
        </h1>
        <p role="alert" className="mt-5 max-w-[44ch] text-pretty text-lg">
          We hit a temporary problem loading it. Try again in a moment, or go
          back to the start.
        </p>
        <div className="mt-8 flex flex-wrap items-center gap-3">
          <Button variant="primary" onPress={retry}>
            Try again
          </Button>
          <Link href="/" className={buttonVariants({ variant: "ghost" })}>
            Back to home
          </Link>
        </div>
      </main>
    </div>
  );
}
