import { getTopicSource, withTimes } from "@/lib/topic-source";
import Link from "next/link";
import type { CSSProperties } from "react";

export interface RoundTopic {
  id: string;
  category: string;
  title: string;
  target_minutes: number;
}

/**
 * A round drawn to scale: every block's size is its share of the minutes.
 * Wide screens run left to right. Narrow screens run top to bottom.
 */
export function RoundBlocks({
  topics,
  getHref,
}: {
  topics: readonly RoundTopic[];
  /** When set, each block links to that topic's details. */
  getHref?: (topic: RoundTopic) => string;
}) {
  return (
    <ol className="flex flex-col divide-y divide-separator border-y border-separator md:flex-row md:divide-x md:divide-y-0">
      {withTimes(topics).map(({ topic, start, end }) => {
        const source = getTopicSource(topic.category);
        const content = (
          <>
            <span className="line-clamp-2 text-sm font-medium leading-snug">
              {topic.title}
            </span>
            <span className="flex flex-wrap items-baseline justify-between gap-x-3 text-xs text-muted">
              <span className="tabular-nums">
                {start} to {end} min
              </span>
              <span>{source.label}</span>
            </span>
          </>
        );
        const blockClass =
          "flex w-full flex-col justify-between gap-4 bg-background px-4 py-3.5 text-foreground first:pl-0 md:first:pl-0";

        return (
          <li
            key={topic.id}
            className="flex min-w-0 md:basis-0"
            style={
              {
                flexGrow: Math.max(topic.target_minutes, 1),
              } as CSSProperties
            }
          >
            {getHref ? (
              <Link
                href={getHref(topic)}
                className={`${blockClass} keyboard-focus transition-colors hover:bg-surface-secondary/60`}
              >
                {content}
              </Link>
            ) : (
              <div className={blockClass}>{content}</div>
            )}
          </li>
        );
      })}
    </ol>
  );
}
