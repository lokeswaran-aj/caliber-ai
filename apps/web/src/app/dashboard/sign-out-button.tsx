"use client";

import { authClient } from "@/lib/auth-client";
import { Button, Spinner } from "@heroui/react";
import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";

export function SignOutButton() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [isSigningOut, setIsSigningOut] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  async function handleSignOut() {
    setErrorMessage(null);
    setIsSigningOut(true);

    try {
      const { error } = await authClient.signOut();
      if (error) {
        setErrorMessage(error.message ?? "Could not sign out. Try again.");
        setIsSigningOut(false);
        return;
      }

      queryClient.clear();
      router.push("/sign-in");
      router.refresh();
    } catch {
      setErrorMessage("Unable to reach the authentication server.");
      setIsSigningOut(false);
    }
  }

  return (
    <div className="flex items-center gap-2">
      {errorMessage ? (
        <span role="alert" className="text-xs font-medium text-danger">
          {errorMessage}
        </span>
      ) : null}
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
  );
}
