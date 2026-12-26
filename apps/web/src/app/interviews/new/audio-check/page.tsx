import { AppShell } from "@/components/app-shell";
import { getSession } from "@/lib/session";
import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { AudioCheckClient } from "./audio-check-client";

export const metadata: Metadata = {
  title: "Mic & speaker check | Caliber AI",
};

function parseDuration(raw: string | undefined): number {
  const num = Number(raw);
  if (num === 15 || num === 20 || num === 30) {
    return num;
  }
  return 15;
}

export default async function AudioCheckPage({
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
  if (!params.resumeId) {
    redirect("/interviews/new/resume");
  }
  if (!params.jdId) {
    redirect(`/interviews/new?resumeId=${encodeURIComponent(params.resumeId)}`);
  }

  return (
    <AppShell user={session.user}>
      <AudioCheckClient
        resumeId={params.resumeId}
        jdId={params.jdId}
        durationMin={parseDuration(params.duration)}
      />
    </AppShell>
  );
}
