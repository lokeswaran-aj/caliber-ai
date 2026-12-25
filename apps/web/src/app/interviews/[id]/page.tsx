import { SignOutButton } from "@/app/dashboard/sign-out-button";
import { BrandMark } from "@/components/brand-mark";
import { getSession } from "@/lib/session";
import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { InterviewPlanClient } from "./interview-plan-client";

export const metadata: Metadata = {
  title: "Interview Plan Preview — Caliber AI",
};

export default async function InterviewPlanPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const session = await getSession();
  if (!session) {
    redirect("/sign-in");
  }

  const { id } = await params;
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
            <Link
              href="/interviews/new"
              className="text-sm text-muted transition-colors hover:text-foreground"
            >
              New Interview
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

      <main className="mx-auto flex w-full max-w-5xl flex-1 flex-col gap-6 px-4 py-8 sm:px-6 sm:py-10">
        <InterviewPlanClient interviewId={id} />
      </main>
    </div>
  );
}
