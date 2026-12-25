import { BrandMark } from "@/components/brand-mark";
import { auth } from "@/lib/auth";
import { buttonVariants } from "@heroui/styles";
import { headers } from "next/headers";
import Link from "next/link";

const WORKFLOW_STEPS = [
  {
    step: "01",
    title: "Resume & role intake",
    detail:
      "Ground every interview round in the projects you actually shipped and the role requirements you are targeting.",
  },
  {
    step: "02",
    title: "Live voice interview",
    detail:
      "Answer natural, adaptive follow-up questions with real-time turn-taking over a low-latency voice room.",
  },
  {
    step: "03",
    title: "Evidence-backed review",
    detail:
      "Inspect structured dimension scores, concrete transcript quotes, and targeted areas to tighten before the real loop.",
  },
] as const;

export default async function HomePage() {
  const session = await auth.api.getSession({
    headers: await headers(),
  });

  return (
    <div className="flex min-h-screen flex-col bg-background">
      <header className="border-b border-separator bg-surface/80 backdrop-blur-sm">
        <div className="mx-auto flex w-full max-w-5xl items-center justify-between px-4 py-4 sm:px-6">
          <BrandMark />
          <nav aria-label="Account navigation" className="flex items-center gap-2">
            {session ? (
              <Link
                href="/dashboard"
                className={buttonVariants({ variant: "primary", size: "sm" })}
              >
                Open dashboard
              </Link>
            ) : (
              <>
                <Link
                  href="/sign-in"
                  className={buttonVariants({ variant: "ghost", size: "sm" })}
                >
                  Sign in
                </Link>
                <Link
                  href="/sign-up"
                  className={buttonVariants({ variant: "primary", size: "sm" })}
                >
                  Create account
                </Link>
              </>
            )}
          </nav>
        </div>
      </header>

      <main className="mx-auto flex w-full max-w-5xl flex-1 flex-col justify-center px-4 py-14 sm:px-6 sm:py-20">
        <section className="max-w-2xl">
          <p className="text-xs font-medium uppercase tracking-widest text-muted">
            Technical Interview Studio
          </p>
          <h1 className="mt-3 text-3xl font-semibold tracking-tight text-foreground sm:text-5xl sm:leading-[1.1]">
            Practice technical interviews grounded in your actual work.
          </h1>
          <p className="mt-5 text-base leading-relaxed text-muted sm:text-lg">
            Caliber AI pairs your resume and target job description with a live
            voice interviewer that probes architectural decisions, trade-offs,
            and debugging depth—just like a real hiring bar.
          </p>

          <div className="mt-8 flex flex-wrap items-center gap-3">
            {session ? (
              <Link
                href="/dashboard"
                className={buttonVariants({ variant: "primary", size: "lg" })}
              >
                Go to dashboard
              </Link>
            ) : (
              <>
                <Link
                  href="/sign-up"
                  className={buttonVariants({ variant: "primary", size: "lg" })}
                >
                  Start practicing
                </Link>
                <Link
                  href="/sign-in"
                  className={buttonVariants({ variant: "outline", size: "lg" })}
                >
                  Sign in to your account
                </Link>
              </>
            )}
          </div>
        </section>

        <section
          aria-labelledby="how-it-works-heading"
          className="mt-16 border-t border-separator pt-10"
        >
          <h2
            id="how-it-works-heading"
            className="text-sm font-medium uppercase tracking-wider text-muted"
          >
            How a session works
          </h2>
          <div className="mt-5 grid grid-cols-1 gap-4 md:grid-cols-3">
            {WORKFLOW_STEPS.map((item) => (
              <article
                key={item.step}
                className="flex flex-col gap-2 rounded-xl border border-border bg-surface p-5"
              >
                <span className="font-mono text-xs font-medium text-muted">
                  {item.step}
                </span>
                <h3 className="text-base font-semibold text-foreground">
                  {item.title}
                </h3>
                <p className="text-sm leading-relaxed text-muted">
                  {item.detail}
                </p>
              </article>
            ))}
          </div>
        </section>
      </main>
    </div>
  );
}
