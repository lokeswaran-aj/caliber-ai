"use client";

import { InlineSpinner } from "@/components/inline-spinner";
import { clearCachedAuthToken } from "@/lib/api-client";
import { authClient } from "@/lib/auth-client";
import { Button } from "@heroui/react";
import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useEffect, useState, useTransition } from "react";

export function SignOutButton() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isRedirecting, startTransition] = useTransition();
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const isPending = isSubmitting || isRedirecting;

  useEffect(() => {
    if (!errorMessage) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setErrorMessage(null);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [errorMessage]);

  async function handleSignOut() {
    setErrorMessage(null);
    setIsSubmitting(true);

    try {
      const { error } = await authClient.signOut();
      if (error) {
        setErrorMessage(error.message ?? "Could not sign out. Try again.");
        setIsSubmitting(false);
        return;
      }

      clearCachedAuthToken();
      queryClient.clear();
      startTransition(() => {
        router.push("/sign-in");
        router.refresh();
      });
    } catch {
      setErrorMessage("Unable to reach the authentication server.");
      setIsSubmitting(false);
    }
  }

  return (
    <div className="relative">
      <Button
        size="sm"
        variant="outline"
        isPending={isPending}
        onPress={() => void handleSignOut()}
        className="whitespace-nowrap rounded-lg"
      >
        {({ isPending: pending }) => (
          <>
            {pending ? <InlineSpinner /> : null}
            {pending ? "Signing out…" : "Sign out"}
          </>
        )}
      </Button>

      {errorMessage ? (
        <div
          role="alert"
          className="absolute right-0 top-full z-30 mt-2 flex w-64 items-start justify-between gap-2 rounded-lg border border-danger/30 bg-surface p-2.5 text-xs font-medium text-danger shadow-md"
        >
          <span>{errorMessage}</span>
          <button
            type="button"
            aria-label="Dismiss sign out error"
            onClick={() => setErrorMessage(null)}
            className="inline-flex size-6 shrink-0 items-center justify-center rounded text-muted transition-colors hover:bg-surface-secondary hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
          >
            &times;
          </button>
        </div>
      ) : null}
    </div>
  );
}
