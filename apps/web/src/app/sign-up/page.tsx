import { AuthShell } from "@/components/auth-shell";
import { getSession } from "@/lib/session";
import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { SignUpForm } from "./sign-up-form";

export const metadata: Metadata = {
  title: "Create account | Caliber AI",
};

export default async function SignUpPage() {
  if (await getSession()) {
    redirect("/dashboard");
  }

  return (
    <AuthShell
      title="Create your account"
      description="Then add a resume and a job, and plan your first round."
      footerPrompt="Already have an account?"
      footerLinkLabel="Sign in"
      footerLinkHref="/sign-in"
    >
      <SignUpForm />
    </AuthShell>
  );
}
