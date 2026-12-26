import Link from "next/link";

export type SetupStep = "resume" | "job" | "audio";

interface SetupStepsProps {
  current: SetupStep;
  resumeHref?: string;
  jobHref?: string;
}

const STEPS: ReadonlyArray<{ id: SetupStep; label: string }> = [
  { id: "resume", label: "1. Resume" },
  { id: "job", label: "2. Job description" },
  { id: "audio", label: "3. Mic & speaker" },
];

export function SetupSteps({
  current,
  resumeHref = "/interviews/new/resume",
  jobHref,
}: SetupStepsProps) {
  const currentIndex = STEPS.findIndex((step) => step.id === current);

  return (
    <nav aria-label="Interview setup progress">
      <ol className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
        {STEPS.map((step, index) => {
          const isCurrent = step.id === current;
          const isCompleted = index < currentIndex;
          const href =
            step.id === "resume"
              ? resumeHref
              : step.id === "job"
                ? jobHref
                : undefined;

          return (
            <li key={step.id} className="flex items-center gap-2">
              {index > 0 ? (
                <span aria-hidden="true" className="text-border">
                  /
                </span>
              ) : null}
              {isCurrent ? (
                <span
                  aria-current="step"
                  className="font-semibold text-foreground"
                >
                  {step.label}
                </span>
              ) : isCompleted && href ? (
                <Link
                  href={href}
                  className="keyboard-focus rounded-sm text-muted transition-colors hover:text-foreground"
                >
                  {step.label}
                </Link>
              ) : (
                <span className="text-muted">{step.label}</span>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
