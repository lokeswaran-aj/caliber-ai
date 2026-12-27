import { getSession } from "@/lib/session";
import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { InterviewReportClient } from "./interview-report-client";

export const metadata: Metadata = {
  title: "Interview report | Caliber AI",
};

export default async function InterviewReportPage({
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
    <InterviewReportClient
      interviewId={id}
      userEmail={user.email ?? ""}
      userName={user.name ?? user.email ?? "You"}
    />
  );
}
