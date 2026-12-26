import { AppShell } from "@/components/app-shell";
import { getSession } from "@/lib/session";
import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { InterviewSetupClient } from "./interview-setup-client";

export const metadata: Metadata = {
  title: "Job description | Caliber AI",
};

function parseDuration(raw: string | undefined): number {
  const num = Number(raw);
  if (num === 15 || num === 20 || num === 30) {
    return num;
  }
  return 15;
}

export default async function NewInterviewPage({
  searchParams,
}: {
  searchParams: Promise<{
    resumeId?: string;
    jdId?: string;
    duration?: string;
  }>;
}) {
  const session = await getSession();

  if (!session) {
    redirect("/sign-in");
  }

  const params = await searchParams;

  return (
    <AppShell user={session.user}>
      <InterviewSetupClient
        initialResumeId={params.resumeId ?? null}
        initialJdId={params.jdId ?? null}
        initialDuration={parseDuration(params.duration)}
      />
    </AppShell>
  );
}
