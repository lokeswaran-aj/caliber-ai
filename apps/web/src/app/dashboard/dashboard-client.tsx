"use client";

import { BrandMark } from "@/components/brand-mark";
import { authClient } from "@/lib/auth-client";
import {
  Alert,
  Button,
  Card,
  Chip,
  Separator,
  Spinner,
} from "@heroui/react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { BackendVerificationCard } from "./backend-verification-card";

export interface SessionUser {
  id: string;
  name: string;
  email: string;
}

interface DashboardClientProps {
  user: SessionUser;
}

export function DashboardClient({ user }: DashboardClientProps) {
  const router = useRouter();
  const [isSigningOut, setIsSigningOut] = useState(false);
  const [signOutError, setSignOutError] = useState<string | null>(null);

  async function handleSignOut() {
    setSignOutError(null);
    setIsSigningOut(true);
    try {
      const { error } = await authClient.signOut();
      if (error) {
        setSignOutError(error.message ?? "Could not sign out. Try again.");
        setIsSigningOut(false);
        return;
      }
      router.push("/sign-in");
      router.refresh();
    } catch {
      setSignOutError("Unable to reach the authentication server.");
      setIsSigningOut(false);
    }
  }

  return (
    <div className="flex min-h-screen flex-col bg-background">
      <header className="sticky top-0 z-10 border-b border-separator bg-surface/90 backdrop-blur-sm">
        <div className="mx-auto flex w-full max-w-5xl items-center justify-between gap-4 px-4 py-3.5 sm:px-6">
          <BrandMark href="/dashboard" />
          <div className="flex items-center gap-3">
            <span className="hidden text-sm text-muted sm:inline">
              {user.email}
            </span>
            <Button
              size="sm"
              variant="outline"
              isPending={isSigningOut}
              onPress={() => void handleSignOut()}
            >
              {({ isPending }) => (
                <>
                  {isPending ? <Spinner color="current" size="sm" /> : null}
                  {isPending ? "Signing out..." : "Sign out"}
                </>
              )}
            </Button>
          </div>
        </div>
      </header>

      <main className="mx-auto flex w-full max-w-5xl flex-1 flex-col gap-8 px-4 py-8 sm:px-6 sm:py-10">
        {signOutError ? (
          <Alert status="danger" role="alert">
            <Alert.Indicator />
            <Alert.Content>
              <Alert.Title>Sign out failed</Alert.Title>
              <Alert.Description>{signOutError}</Alert.Description>
            </Alert.Content>
          </Alert>
        ) : null}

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

        <section aria-labelledby="account-overview-heading" className="space-y-4">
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
            <Card variant="secondary">
              <Card.Header className="flex-row items-center justify-between gap-2">
                <Card.Title>Resume &amp; Job Description</Card.Title>
                <Chip color="default" variant="soft" size="sm">
                  Coming soon
                </Chip>
              </Card.Header>
              <Card.Content>
                <p className="text-sm leading-relaxed text-muted">
                  Upload your PDF resume and paste a target role description so
                  interview questions adapt to your actual projects.
                </p>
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
