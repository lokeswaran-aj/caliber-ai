/** Chevron for a `<details className="group">` summary. Turns when open. */
export function DisclosureIcon() {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      strokeLinejoin="round"
      className="size-4 shrink-0 transition-transform duration-200 group-open:rotate-90 motion-reduce:transition-none"
    >
      <path d="m6 3.5 4.5 4.5L6 12.5" />
    </svg>
  );
}
