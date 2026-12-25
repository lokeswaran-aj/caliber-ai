"use client";

import { BrandMark } from "@/components/brand-mark";
import { Card } from "@heroui/react";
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
    <div className="flex min-h-screen flex-col bg-background">
      <header className="mx-auto flex w-full max-w-5xl items-center justify-between px-4 py-6 sm:px-6">
        <BrandMark />
        <Link
          href="/"
          className="text-sm font-medium text-muted transition-colors hover:text-foreground"
        >
          Back to home
        </Link>
      </header>

      <main className="mx-auto flex w-full max-w-md flex-1 flex-col justify-center px-4 pb-16 pt-4 sm:px-6">
        <Card className="w-full p-2 sm:p-3">
          <Card.Header className="gap-1.5 pb-2">
            <h1 className="text-xl font-semibold tracking-tight text-foreground">
              {title}
            </h1>
            <Card.Description>{description}</Card.Description>
          </Card.Header>

          <Card.Content className="pt-2">{children}</Card.Content>

          <Card.Footer className="justify-center border-t border-separator pt-4 text-sm text-muted">
            <span>{footerPrompt}</span>
            <Link
              href={footerLinkHref}
              className="ml-1.5 font-medium text-foreground underline underline-offset-4 transition-colors hover:text-accent"
            >
              {footerLinkLabel}
            </Link>
          </Card.Footer>
        </Card>
      </main>
    </div>
  );
}
