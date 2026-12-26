export type TopicCategory =
  | "resume_deep_dive"
  | "jd_technical"
  | "memory_probe";

export interface TopicSource {
  label: string;
  /** Solid block fill with its paired text colour. */
  blockClass: string;
}

const TOPIC_SOURCES: Record<TopicCategory, TopicSource> = {
  resume_deep_dive: {
    label: "From your resume",
    blockClass: "bg-from-resume text-from-resume-ink",
  },
  jd_technical: {
    label: "From the job",
    blockClass: "bg-from-role text-from-role-ink",
  },
  memory_probe: {
    label: "From a past mistake",
    blockClass: "bg-from-memory text-from-memory-ink",
  },
};

export function getTopicSource(category: string): TopicSource {
  return (
    TOPIC_SOURCES[category as TopicCategory] ?? {
      label: "General",
      blockClass: "bg-surface-tertiary text-foreground",
    }
  );
}

export interface TimedTopic<T> {
  topic: T;
  start: number;
  end: number;
}

/** Adds running start and end minutes to an ordered list of topics. */
export function withTimes<T extends { target_minutes: number }>(
  topics: readonly T[],
): Array<TimedTopic<T>> {
  let clock = 0;
  return topics.map((topic) => {
    const start = clock;
    clock += topic.target_minutes;
    return { topic, start, end: clock };
  });
}
