export interface InlineSpinnerProps {
  className?: string;
}

/**
 * Decorative inline spinner that inherits `currentColor`, respects
 * `prefers-reduced-motion`, and stays hidden from assistive technology
 * (so buttons and status chips announce only their own text label).
 */
export function InlineSpinner({ className = "size-3.5" }: InlineSpinnerProps) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 16 16"
      fill="none"
      className={`shrink-0 animate-spin motion-reduce:animate-none ${className}`}
    >
      <circle
        cx="8"
        cy="8"
        r="6"
        stroke="currentColor"
        strokeOpacity="0.25"
        strokeWidth="2"
      />
      <path
        d="M14 8a6 6 0 0 0-6-6"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
      />
    </svg>
  );
}
