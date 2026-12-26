import Link from "next/link";

interface BrandMarkProps {
  href?: string;
  inverted?: boolean;
  compactOnMobile?: boolean;
}

/**
 * Calibrated acoustic reticle & vernier waveform emblem.
 * Keeps `whitespace-nowrap` and `shrink-0` so the wordmark never breaks across lines on narrow viewports.
 */
export function BrandMark({
  href = "/",
  inverted = false,
  compactOnMobile = false,
}: BrandMarkProps) {
  return (
    <Link
      href={href}
      aria-label="Caliber AI"
      className={`inline-flex shrink-0 items-center gap-2.5 whitespace-nowrap rounded-md transition-opacity hover:opacity-85 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus focus-visible:ring-offset-2 ${
        inverted ? "text-studio-foreground" : "text-foreground"
      }`}
    >
      <span
        aria-hidden="true"
        className={`flex size-8 shrink-0 items-center justify-center rounded-lg ${
          inverted
            ? "border border-studio-border bg-studio-elevated text-studio-signal"
            : "bg-accent text-accent-foreground"
        }`}
      >
        <svg
          width="18"
          height="18"
          viewBox="0 0 18 18"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
        >
          {/* Graduated acoustic signal bars */}
          <path
            d="M4 6.5V11.5M7.33 4V14M10.67 5.5V12.5M14 7.5V10.5"
            stroke="currentColor"
            strokeWidth="1.65"
            strokeLinecap="round"
          />
          {/* Fine horizontal calibration datum */}
          <path
            d="M2.25 9H15.75"
            stroke="currentColor"
            strokeOpacity="0.4"
            strokeWidth="1"
            strokeLinecap="round"
          />
        </svg>
      </span>
      <span
        className={`text-[15px] font-semibold tracking-tight ${
          compactOnMobile ? "hidden sm:inline" : ""
        }`}
      >
        Caliber AI
      </span>
    </Link>
  );
}
