import { BrandMark } from "@/components/brand-mark";
import { buttonVariants } from "@heroui/styles";
import Link from "next/link";

const CAPABILITIES = [
  {
    title: "Grounded in your real work",
    detail:
      "Upload your resume and target job description. Every opening prompt and follow-up anchors directly to the systems you shipped and the hiring bar of the role.",
  },
  {
    title: "Real-time voice rehearsal",
    detail:
      "Practice out loud in time-boxed rounds with structured probes and progressive interviewer nudges—defending trade-offs under realistic pressure instead of text flashcards.",
  },
  {
    title: "Evidence-backed debrief",
    detail:
      "Review concrete strengths, missed edge cases, and recurring blind spots across sessions so each round targets what actually slowed you down last time.",
  },
] as const;

const METER_BARS = [
  "42%",
  "74%",
  "52%",
  "94%",
  "66%",
  "84%",
  "46%",
  "70%",
  "88%",
  "50%",
  "72%",
  "38%",
] as const;

export default function HomePage() {
  return (
    <div className="flex min-h-dvh flex-col bg-background">
      <header className="border-b border-separator bg-surface">
        <div className="mx-auto flex w-full max-w-6xl items-center justify-between gap-4 px-4 py-3.5 sm:px-6">
          <BrandMark />
          <nav
            aria-label="Account navigation"
            className="flex shrink-0 items-center gap-2"
          >
            <Link
              href="/sign-in"
              className={`${buttonVariants({ variant: "ghost", size: "sm" })} rounded-lg`}
            >
              Sign in
            </Link>
            <Link
              href="/sign-up"
              className={`${buttonVariants({ variant: "primary", size: "sm" })} rounded-lg`}
            >
              Create account
            </Link>
          </nav>
        </div>
      </header>

      <main
        id="main-content"
        tabIndex={-1}
        className="mx-auto flex w-full max-w-6xl flex-1 flex-col justify-center px-4 py-12 focus:outline-none sm:px-6 sm:py-16 lg:py-20"
      >
        <section className="grid grid-cols-1 items-center gap-10 lg:grid-cols-12 lg:gap-12">
          <div className="lg:col-span-6">
            <h1 className="text-balance text-3xl font-semibold tracking-tight text-foreground sm:text-5xl sm:leading-[1.08]">
              Practice technical interviews grounded in your actual work.
            </h1>
            <p className="mt-5 max-w-xl text-base leading-relaxed text-muted sm:text-lg">
              Caliber AI pairs your resume and target job description with a
              real-time voice interviewer that probes architecture decisions,
              debugging depth, and trade-offs—with calibrated nudges when you
              get stuck.
            </p>

            <div className="mt-8 flex flex-wrap items-center gap-3">
              <Link
                href="/sign-up"
                className={`${buttonVariants({ variant: "primary", size: "lg" })} rounded-lg`}
              >
                Start practicing
              </Link>
              <Link
                href="/sign-in"
                className={`${buttonVariants({ variant: "outline", size: "lg" })} rounded-lg`}
              >
                Sign in
              </Link>
            </div>

            <dl className="mt-8 flex flex-wrap items-center gap-x-6 gap-y-2 border-t border-separator pt-6 text-xs text-muted">
              <div className="whitespace-nowrap">
                <dt className="sr-only">Round length</dt>
                <dd>
                  <span className="font-mono tabular-nums text-foreground">
                    15–30 min
                  </span>{" "}
                  voice rounds
                </dd>
              </div>
              <div className="whitespace-nowrap">
                <dt className="sr-only">Inputs</dt>
                <dd>
                  <span className="font-medium text-foreground">
                    Resume + JD
                  </span>{" "}
                  tailored probes
                </dd>
              </div>
              <div className="whitespace-nowrap">
                <dt className="sr-only">Pacing</dt>
                <dd>
                  <span className="font-medium text-foreground">
                    Structured
                  </span>{" "}
                  pacing
                </dd>
              </div>
            </dl>
          </div>

          <div className="lg:col-span-6">
            <figure
              aria-label="Sample Caliber AI technical interview brief and live pacing preview"
              className="overflow-hidden rounded-xl border border-studio-border bg-studio text-studio-foreground shadow-sm"
            >
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-studio-border px-4 py-3 sm:px-5">
                <div className="flex items-center gap-2 text-xs font-medium">
                  <span
                    aria-hidden="true"
                    className="size-2 rounded-full bg-studio-signal"
                  />
                  <span>Voice Round &middot; Senior Full-Stack</span>
                </div>
                <span className="font-mono text-xs tabular-nums text-studio-muted">
                  04:18 / 15:00
                </span>
              </div>

              <div className="space-y-4 p-4 sm:p-5">
                <div className="flex items-center justify-between gap-2 text-xs text-studio-muted">
                  <span>Topic 1 of 3 &middot; Resume Deep Dive</span>
                  <span className="font-mono tabular-nums">5 min</span>
                </div>

                <blockquote className="text-sm leading-relaxed text-studio-foreground sm:text-[15px]">
                  &ldquo;You cut retrieval latency by 42% moving to hybrid
                  search. What failed at p99 when combining BM25 with dense
                  embeddings, and how did you bound tail latency?&rdquo;
                </blockquote>

                <div className="rounded-lg border border-studio-amber/30 bg-studio-amber/[0.07] px-3.5 py-2.5">
                  <p className="flex items-center gap-2 font-mono text-[11px] font-medium text-studio-amber">
                    <span
                      aria-hidden="true"
                      className="size-1.5 rounded-full bg-studio-amber"
                    />
                    <span>Interviewer Cue &middot; Nudge 1</span>
                  </p>
                  <p className="mt-1 text-xs leading-relaxed text-studio-muted">
                    Ask how reciprocal rank fusion weights were tuned and
                    whether reranker timeouts degraded recall.
                  </p>
                </div>

                <div className="flex items-center justify-between gap-4 border-t border-studio-border pt-3.5">
                  <div
                    aria-hidden="true"
                    className="flex h-6 items-end gap-1"
                  >
                    {METER_BARS.map((height, index) => (
                      <span
                        key={index}
                        className="w-0.5 rounded-full bg-studio-signal/80"
                        style={{ height }}
                      />
                    ))}
                  </div>
                  <div className="flex min-w-0 flex-1 flex-col gap-1.5">
                    <div
                      aria-hidden="true"
                      className="flex h-1.5 w-full overflow-hidden rounded-full bg-studio-elevated"
                    >
                      <span className="w-1/3 bg-studio-signal" />
                      <span className="w-1/3 border-l border-studio bg-studio-foreground/30" />
                      <span className="w-1/3 border-l border-studio bg-studio-amber/75" />
                    </div>
                    <div className="flex justify-between font-mono text-[11px] tabular-nums text-studio-muted">
                      <span>Resume 5m</span>
                      <span>Role 5m</span>
                      <span>Probe 5m</span>
                    </div>
                  </div>
                </div>
              </div>
            </figure>
          </div>
        </section>

        <section
          aria-labelledby="how-it-works-heading"
          className="mt-16 border-t border-separator pt-10 sm:mt-20 sm:pt-12"
        >
          <h2
            id="how-it-works-heading"
            className="text-sm font-semibold text-foreground"
          >
            How a session works
          </h2>
          <div className="mt-6 grid grid-cols-1 gap-8 md:grid-cols-3 md:gap-10">
            {CAPABILITIES.map((item) => (
              <div key={item.title} className="space-y-2">
                <h3 className="text-base font-semibold tracking-tight text-foreground">
                  {item.title}
                </h3>
                <p className="text-sm leading-relaxed text-muted">
                  {item.detail}
                </p>
              </div>
            ))}
          </div>
        </section>
      </main>

      <footer className="border-t border-separator bg-surface">
        <div className="mx-auto flex w-full max-w-6xl items-center justify-between gap-4 px-4 py-4 text-xs text-muted sm:px-6">
          <span>Caliber AI &middot; Technical Interview Studio</span>
          <Link
            href="/sign-up"
            className="rounded-sm font-medium text-foreground underline-offset-4 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
          >
            Create a free account
          </Link>
        </div>
      </footer>
    </div>
  );
}
