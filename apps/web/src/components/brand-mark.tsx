import Link from "next/link";

interface BrandMarkProps {
  href?: string;
}

export function BrandMark({ href = "/" }: BrandMarkProps) {
  return (
    <Link
      href={href}
      className="inline-flex items-center gap-2.5 text-foreground transition-opacity hover:opacity-80 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-focus rounded-md"
    >
      <span
        aria-hidden="true"
        className="flex h-8 w-8 items-center justify-center rounded-lg bg-foreground text-background"
      >
        <svg
          width="16"
          height="16"
          viewBox="0 0 16 16"
          fill="none"
          xmlns="http://www.w3.org/2000/svg"
        >
          <path
            d="M3 3.5H13M3 12.5H13M8 3.5V12.5M5.5 6.5L8 9L10.5 6.5"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </span>
      <span className="text-base font-semibold tracking-tight">Caliber AI</span>
    </Link>
  );
}
