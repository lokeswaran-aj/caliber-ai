import { AppShell } from "@/components/app-shell";
import { getSession } from "@/lib/session";
import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { BackendVerificationCard } from "./backend-verification-card";
import { DashboardHomeClient } from "./dashboard-home-client";

export const metadata: Metadata = {
  title: "Dashboard | Caliber AI",
};

export default async function DashboardPage() {
  const session = await getSession();

  if (!session) {
    redirect("/sign-in");
  }

  return (
    <AppShell user={session.user}>
      <div className="flex flex-col gap-8">
        <BackendVerificationCard />
        <DashboardHomeClient />
      </div>
    </AppShell>
  );
}
