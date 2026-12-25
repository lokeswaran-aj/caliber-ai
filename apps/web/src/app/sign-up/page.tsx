import { AuthShell } from "@/components/auth-shell";
import { getSession } from "@/lib/session";
import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { SignUpForm } from "./sign-up-form";

export const metadata: Metadata = {
  title: "Create account — Caliber AI",
};

export default async function SignUpPage() {
  if (await getSession()) {
    redirect("/dashboard");
  }

  return (
    <AuthShell
      title="Create your Caliber AI account"
      description="Sign up with your email and password to start preparing."
      footerPrompt="Already have an account?"
      footerLinkLabel="Sign in"
      footerLinkHref="/sign-in"
    >
      <SignUpForm />
    </AuthShell>
  );
}
