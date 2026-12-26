import { BrandMark } from "@/components/brand-mark";
import { HotSeatHeroPhoto } from "@/components/hot-seat-photo";
import { RoundDemo } from "@/components/round-demo";
import { buttonVariants } from "@heroui/styles";
import Link from "next/link";

const CONTAINER = "mx-auto w-full max-w-7xl px-4 sm:px-6 lg:px-10";
const LARGE_CTA = `${buttonVariants({ variant: "primary", size: "lg" })} keyboard-focus h-12 px-6 md:h-12`;

export default function HomePage() {
  return (
    <div className="flex min-h-dvh flex-col bg-background">
      <div className="relative isolate flex min-h-[46rem] flex-col overflow-hidden bg-sky md:min-h-[min(54rem,92dvh)]">
        <div className="absolute inset-0 -z-10">
          <HotSeatHeroPhoto />
        </div>

        <header className={`${CONTAINER} flex h-20 items-center justify-between`}>
          <BrandMark />
          <Link
            href="/sign-in"
            className="keyboard-focus text-link inline-flex min-h-11 items-center rounded-lg px-2 font-medium"
          >
            Sign in
          </Link>
        </header>

        <main
          id="main-content"
          tabIndex={-1}
          className={`${CONTAINER} pt-6 focus:outline-none md:pt-[9vh]`}
        >
          <h1 className="type-display max-w-[11ch] text-[2.875rem] md:text-7xl lg:text-[5.5rem]">
            Take the hot seat before it counts.
          </h1>
          <p className="mt-5 max-w-[34ch] text-pretty text-lg leading-snug md:mt-7 md:max-w-[40ch] md:text-xl">
            Give Caliber your resume and a job posting. It plans a timed
            technical interview around both.
          </p>
          <Link href="/sign-up" className={`${LARGE_CTA} mt-7 md:mt-9`}>
            Plan my first round
          </Link>
        </main>
      </div>

      <section
        aria-labelledby="example-heading"
        className={`${CONTAINER} py-20 md:py-32`}
      >
        <h2
          id="example-heading"
          className="type-display max-w-[18ch] text-4xl md:text-6xl"
        >
          Fifteen minutes, planned to the minute.
        </h2>
        <p className="mt-5 max-w-[56ch] text-pretty text-lg text-muted">
          This is an example round for a full-stack AI engineer. Every block is
          a topic, drawn to the time it gets. Pick one to see the opening
          question.
        </p>
        <div className="mt-10 md:mt-14">
          <RoundDemo />
        </div>
      </section>

      <section
        aria-label="Where the questions come from"
        className="grid md:grid-cols-2"
      >
        <div className="bg-from-resume px-4 py-16 text-from-resume-ink sm:px-6 md:py-28 lg:px-10">
          <div className="max-w-140 md:ml-auto">
            <h2 className="type-display text-4xl md:text-5xl">
              Your resume gets questioned.
            </h2>
            <p className="mt-5 max-w-[44ch] text-pretty text-lg">
              Caliber reads the roles and projects in your PDF, then asks about
              the systems you built and the trade-offs you made. You check what
              it read before you plan a round.
            </p>
          </div>
        </div>
        <div className="bg-from-role px-4 py-16 text-from-role-ink sm:px-6 md:py-28 lg:px-10">
          <div className="max-w-140">
            <h2 className="type-display text-4xl md:text-5xl">
              The job sets the bar.
            </h2>
            <p className="mt-5 max-w-[44ch] text-pretty text-lg">
              Paste a posting link, upload a PDF, or drop in the text. The
              skills and responsibilities it lists become the rest of your
              round. No posting yet? Start with a sample role.
            </p>
          </div>
        </div>
      </section>

      <section
        aria-labelledby="close-heading"
        className="bg-tomato text-foreground"
      >
        <div
          className={`${CONTAINER} flex flex-col items-start gap-8 py-20 md:flex-row md:items-end md:justify-between md:py-28`}
        >
          <div>
            <h2
              id="close-heading"
              className="type-display max-w-[14ch] text-5xl md:text-7xl"
            >
              Go on, have a seat.
            </h2>
            <p className="mt-5 max-w-[46ch] text-pretty text-lg">
              Interview plans are ready to use today. Live voice rounds with an
              AI interviewer come next, and they will run on the same plan.
            </p>
          </div>
          <Link href="/sign-up" className={`${LARGE_CTA} shrink-0`}>
            Create an account
          </Link>
        </div>
      </section>

      <footer
        className={`${CONTAINER} flex flex-wrap items-center justify-between gap-x-8 gap-y-3 py-8 text-sm text-muted`}
      >
        <BrandMark />
        <p className="max-w-[60ch] text-pretty">
          Your resumes and job descriptions stay in your account, and you can
          delete them at any time.
        </p>
      </footer>
    </div>
  );
}
