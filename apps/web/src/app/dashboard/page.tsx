import { BrandMark } from "@/components/brand-mark";
import { getSession } from "@/lib/session";
import { Card, Chip, Separator } from "@heroui/react";
import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { BackendVerificationCard } from "./backend-verification-card";
import { SignOutButton } from "./sign-out-button";

export const metadata: Metadata = {
  title: "Dashboard — Caliber AI",
};

export default async function DashboardPage() {
  const session = await getSession();

  if (!session) {
    redirect("/sign-in");
  }

  const { user } = session;

  return (
    <div className="flex min-h-screen flex-col bg-background">
      <header className="sticky top-0 z-10 border-b border-separator bg-surface/90 backdrop-blur-sm">
        <div className="mx-auto flex w-full max-w-5xl items-center justify-between gap-4 px-4 py-3.5 sm:px-6">
          <BrandMark href="/dashboard" />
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
              Workspace
            </p>
            <h1 className="mt-1 text-2xl font-semibold tracking-tight text-foreground sm:text-3xl">
              Welcome back, {user.name}
            </h1>
          </div>
          <Chip color="success" variant="soft" size="sm">
            Session active
          </Chip>
        </section>

        <section
          aria-labelledby="account-overview-heading"
          className="space-y-4"
        >
          <h2
            id="account-overview-heading"
            className="text-sm font-medium uppercase tracking-wider text-muted"
          >
            Account &amp; Service Status
          </h2>

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <BackendVerificationCard />

            <Card className="lg:col-span-5">
              <Card.Header>
                <Card.Title>Account Profile</Card.Title>
                <Card.Description>
                  Your active signed-in session
                </Card.Description>
              </Card.Header>
              <Card.Content>
                <dl className="space-y-3 text-sm">
                  <div>
                    <dt className="text-xs font-medium text-muted">Name</dt>
                    <dd className="mt-0.5 font-medium text-foreground">
                      {user.name}
                    </dd>
                  </div>
                  <Separator />
                  <div>
                    <dt className="text-xs font-medium text-muted">Email</dt>
                    <dd className="mt-0.5 text-foreground">{user.email}</dd>
                  </div>
                  <Separator />
                  <div>
                    <dt className="text-xs font-medium text-muted">
                      Account ID
                    </dt>
                    <dd className="mt-0.5 break-all font-mono text-xs text-muted">
                      {user.id}
                    </dd>
                  </div>
                </dl>
              </Card.Content>
            </Card>
          </div>
        </section>

        <section aria-labelledby="roadmap-heading" className="space-y-4">
          <h2
            id="roadmap-heading"
            className="text-sm font-medium uppercase tracking-wider text-muted"
          >
            Interview Pipeline
          </h2>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <Card>
              <Card.Header className="flex-row items-center justify-between gap-2">
                <Card.Title>Resume &amp; Interview Setup</Card.Title>
                <Chip color="accent" variant="soft" size="sm">
                  Available
                </Chip>
              </Card.Header>
              <Card.Content className="space-y-4">
                <p className="text-sm leading-relaxed text-muted">
                  Upload your PDF resume for structured Sarvam Document AI
                  extraction so interview questions adapt to your real projects.
                </p>
                <div>
                  <Link
                    href="/interviews/new"
                    className="inline-flex h-9 items-center justify-center rounded-full bg-accent px-4 text-sm font-medium text-accent-foreground transition-opacity hover:opacity-90"
                  >
                    Start Resume Intake &rarr;
                  </Link>
                </div>
              </Card.Content>
            </Card>

            <Card variant="secondary">
              <Card.Header className="flex-row items-center justify-between gap-2">
                <Card.Title>Live Voice Interview Room</Card.Title>
                <Chip color="default" variant="soft" size="sm">
                  Coming soon
                </Chip>
              </Card.Header>
              <Card.Content>
                <p className="text-sm leading-relaxed text-muted">
                  Connect directly to the real-time voice interviewer once your
                  interview brief is prepared.
                </p>
              </Card.Content>
            </Card>
          </div>
        </section>
      </main>
    </div>
  );
}
