import { AuthShell } from "@/components/auth-shell";
import { auth } from "@/lib/auth";
import type { Metadata } from "next";
import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { SignUpForm } from "./sign-up-form";

export const metadata: Metadata = {
  title: "Create account — Caliber AI",
};

export default async function SignUpPage() {
  const session = await auth.api.getSession({
    headers: await headers(),
  });

  if (session) {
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
