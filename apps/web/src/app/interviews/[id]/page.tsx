import { getSession } from "@/lib/session";
import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { InterviewPlanClient } from "./interview-plan-client";

export const metadata: Metadata = {
  title: "Mock Interview — Caliber AI",
};

export default async function InterviewPage({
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
    <InterviewPlanClient
      interviewId={id}
      userEmail={user.email ?? ""}
      userName={user.name ?? user.email ?? "You"}
    />
  );
}
