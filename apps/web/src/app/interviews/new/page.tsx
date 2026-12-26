import { AppShell } from "@/components/app-shell";
import { getSession } from "@/lib/session";
import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { InterviewSetupClient } from "./interview-setup-client";

export const metadata: Metadata = {
  title: "New Interview — Caliber AI",
};

export default async function NewInterviewPage() {
  const session = await getSession();

  if (!session) {
    redirect("/sign-in");
  }

  return (
    <AppShell user={session.user} activeNav="new">
      <div className="flex flex-col gap-6 sm:gap-8">
        <section className="border-b border-separator pb-6">
          <h1 className="text-balance text-2xl font-semibold tracking-tight text-foreground sm:text-3xl">
            Prepare a mock interview
          </h1>
          <p className="mt-1.5 max-w-2xl text-sm text-muted">
            Pair your resume with a target job description—or load a sample role
            in one click—to build a structured, time-boxed interview brief.
          </p>
        </section>

        <InterviewSetupClient />
      </div>
    </AppShell>
  );
}
