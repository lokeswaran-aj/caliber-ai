import { AppShell } from "@/components/app-shell";
import { getSession } from "@/lib/session";
import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { ResumeStepClient } from "./resume-step-client";

export const metadata: Metadata = {
  title: "Resume | Caliber AI",
};

export default async function NewInterviewResumePage() {
  const session = await getSession();

  if (!session) {
    redirect("/sign-in");
  }

  return (
    <AppShell user={session.user}>
      <ResumeStepClient showSteps backHref="/dashboard" />
    </AppShell>
  );
}
