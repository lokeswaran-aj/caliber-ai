import { BrandMark } from "@/components/brand-mark";
import { SignOutButton } from "@/app/dashboard/sign-out-button";
import { getSession } from "@/lib/session";
import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { InterviewSetupClient } from "./interview-setup-client";

export const metadata: Metadata = {
  title: "New Mock Interview — Caliber AI",
};

export default async function NewInterviewPage() {
  const session = await getSession();

  if (!session) {
    redirect("/sign-in");
  }

  const { user } = session;

  return (
    <div className="flex min-h-screen flex-col bg-background">
      <header className="sticky top-0 z-10 border-b border-separator bg-surface/90 backdrop-blur-sm">
        <div className="mx-auto flex w-full max-w-5xl items-center justify-between gap-4 px-4 py-3.5 sm:px-6">
          <div className="flex items-center gap-4">
            <BrandMark href="/dashboard" />
            <Link
              href="/dashboard"
              className="text-sm text-muted transition-colors hover:text-foreground"
            >
              Dashboard
            </Link>
          </div>
          <div className="flex items-center gap-3">
            <span className="hidden text-sm text-muted sm:inline">
              {user.email}
            </span>
            <SignOutButton />
          </div>
        </div>
      </header>

      <main className="mx-auto flex w-full max-w-5xl flex-1 flex-col gap-8 px-4 py-8 sm:px-6 sm:py-10">
        <section className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <p className="text-xs font-medium uppercase tracking-widest text-muted">
              Interview Setup
            </p>
            <h1 className="mt-1 text-2xl font-semibold tracking-tight text-foreground sm:text-3xl">
              Prepare Your Mock Interview
            </h1>
            <p className="mt-1.5 text-sm text-muted">
              Upload your resume and add a target job description (URL, PDF,
              pasted text, or a quick demo preset) so Caliber AI tailors every
              interview question to your background.
            </p>
          </div>
          <Link
            href="/dashboard"
            className="text-sm font-medium text-muted underline-offset-4 hover:text-foreground hover:underline"
          >
            &larr; Back to Dashboard
          </Link>
        </section>

        <InterviewSetupClient />
      </main>
    </div>
  );
}
