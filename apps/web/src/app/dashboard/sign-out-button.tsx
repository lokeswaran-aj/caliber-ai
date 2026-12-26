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
        variant="ghost"
        isPending={isPending}
        onPress={() => void handleSignOut()}
        className="whitespace-nowrap"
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
          className="absolute right-0 top-full z-30 mt-2 flex w-64 items-start justify-between gap-2 rounded-xl bg-overlay p-3 text-sm text-danger shadow-overlay"
        >
          <span>{errorMessage}</span>
          <button
            type="button"
            aria-label="Dismiss sign out error"
            onClick={() => setErrorMessage(null)}
            className="keyboard-focus -mr-1.5 -mt-1.5 inline-flex size-8 shrink-0 items-center justify-center rounded-full text-muted transition-colors hover:bg-default hover:text-foreground"
          >
            <svg
              aria-hidden="true"
              viewBox="0 0 16 16"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.75"
              strokeLinecap="round"
              className="size-4"
            >
              <path d="m4 4 8 8M12 4l-8 8" />
            </svg>
          </button>
        </div>
      ) : null}
    </div>
  );
}
