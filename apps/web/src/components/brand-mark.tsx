import Link from "next/link";

interface BrandMarkProps {
  href?: string;
  compactOnMobile?: boolean;
  /** Use normal dashboard font weight instead of expanded display type. */
  plain?: boolean;
}

/** The hot seat: a tomato side chair beside the wordmark. */
export function BrandMark({
  href = "/",
  compactOnMobile = false,
  plain = false,
}: BrandMarkProps) {
  return (
    <Link
      href={href}
      aria-label="Caliber AI"
      translate="no"
      className="keyboard-focus inline-flex min-h-11 shrink-0 items-center gap-2 whitespace-nowrap rounded-lg text-foreground"
    >
      <svg
        aria-hidden="true"
        viewBox="0 0 24 26"
        fill="none"
        className={plain ? "h-6 w-auto shrink-0" : "h-7 w-auto shrink-0"}
      >
        <path
          d="M7.5 15.5 5.5 24M17.5 16l2.2 8"
          stroke="currentColor"
          strokeWidth="1.9"
          strokeLinecap="round"
        />
        <path
          d="M5.6 3.5c.2 4.4.4 7.2 1.2 9 .6 1.3 1.7 1.7 3.2 1.7h8.5"
          stroke="var(--tomato)"
          strokeWidth="4.6"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
      <span
        className={`${
          plain ? "text-base font-semibold tracking-tight" : "type-heading text-lg"
        } ${compactOnMobile ? "hidden sm:inline" : ""}`}
      >
        Caliber AI
      </span>
    </Link>
  );
}
