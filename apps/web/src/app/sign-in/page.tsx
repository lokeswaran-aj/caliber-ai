import { AuthShell } from "@/components/auth-shell";
import { auth } from "@/lib/auth";
import type { Metadata } from "next";
import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { SignInForm } from "./sign-in-form";

export const metadata: Metadata = {
  title: "Sign in — Caliber AI",
};

export default async function SignInPage() {
  const session = await auth.api.getSession({
    headers: await headers(),
  });

  if (session) {
    redirect("/dashboard");
  }

  return (
    <AuthShell
      title="Sign in to Caliber AI"
      description="Enter your email and password to open your interview workspace."
      footerPrompt="New to Caliber AI?"
      footerLinkLabel="Create an account"
      footerLinkHref="/sign-up"
    >
      <SignInForm />
    </AuthShell>
  );
}
