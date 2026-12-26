import { AuthShell } from "@/components/auth-shell";
import { getSession } from "@/lib/session";
import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { SignInForm } from "./sign-in-form";

export const metadata: Metadata = {
  title: "Sign in | Caliber AI",
};

export default async function SignInPage() {
  if (await getSession()) {
    redirect("/dashboard");
  }

  return (
    <AuthShell
      title="Welcome back"
      description="Sign in to pick up your interview plans."
      footerPrompt="New to Caliber AI?"
      footerLinkLabel="Create an account"
      footerLinkHref="/sign-up"
    >
      <SignInForm />
    </AuthShell>
  );
}
