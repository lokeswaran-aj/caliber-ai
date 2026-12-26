import { AppShell } from "@/components/app-shell";
import { getSession } from "@/lib/session";
import { buttonVariants } from "@heroui/styles";
import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { BackendVerificationCard } from "./backend-verification-card";
import { RecentInterviewsCard } from "./recent-interviews-card";

export const metadata: Metadata = {
  title: "Interviews — Caliber AI",
};

export default async function DashboardPage() {
  const session = await getSession();

  if (!session) {
    redirect("/sign-in");
  }

  const { user } = session;

  return (
    <AppShell user={user} activeNav="dashboard">
      <div className="flex flex-col gap-6 sm:gap-8">
        <section className="flex flex-col gap-4 border-b border-separator pb-6 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <h1 className="text-balance text-2xl font-semibold tracking-tight text-foreground sm:text-3xl">
              Welcome back, {user.name}
            </h1>
            <p className="mt-1 text-sm text-muted">
              Review your generated interview briefs or prepare a new mock
              round.
            </p>
          </div>
          <Link
            href="/interviews/new"
            className={`${buttonVariants({ variant: "primary" })} rounded-lg`}
          >
            New Interview
          </Link>
        </section>

        <BackendVerificationCard />

        <RecentInterviewsCard />
      </div>
    </AppShell>
  );
}
