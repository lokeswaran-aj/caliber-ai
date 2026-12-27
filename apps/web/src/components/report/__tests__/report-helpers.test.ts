import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  findActiveTurnIndex,
  formatDurationLabel,
  formatTimestamp,
  getRubricItems,
  getTopicCategoryMeta,
  getVerdictMeta,
} from "../report-helpers.ts";

describe("formatTimestamp", () => {
  it("formats seconds into MM:SS and H:MM:SS cleanly", () => {
    assert.equal(formatTimestamp(0), "00:00");
    assert.equal(formatTimestamp(9.9), "00:09");
    assert.equal(formatTimestamp(125), "02:05");
    assert.equal(formatTimestamp(3661), "1:01:01");
  });

  it("clamps negative and non-finite inputs safely", () => {
    assert.equal(formatTimestamp(-5), "00:00");
    assert.equal(formatTimestamp(null), "00:00");
    assert.equal(formatTimestamp(undefined), "00:00");
    assert.equal(formatTimestamp(Number.NaN), "00:00");
  });
});

describe("formatDurationLabel", () => {
  it("formats short and minute durations", () => {
    assert.equal(formatDurationLabel(42), "42s");
    assert.equal(formatDurationLabel(120), "2m");
    assert.equal(formatDurationLabel(185), "3m 5s");
    assert.equal(formatDurationLabel(null), null);
  });
});

describe("findActiveTurnIndex", () => {
  const turns = [
    { turn_index: 0, start_offset_sec: 2, end_offset_sec: 8 },
    { turn_index: 1, start_offset_sec: 10, end_offset_sec: 22 },
    { turn_index: 2, start_offset_sec: 40, end_offset_sec: 48 },
  ];

  it("matches exact playhead inside a turn window", () => {
    assert.equal(findActiveTurnIndex(turns, 5), 0);
    assert.equal(findActiveTurnIndex(turns, 15.5), 1);
  });

  it("holds the previous turn across a brief silence gap up to 8s", () => {
    assert.equal(findActiveTurnIndex(turns, 26), 1);
  });

  it("returns null before first turn or during long silence gaps", () => {
    assert.equal(findActiveTurnIndex(turns, 0.5), null);
    assert.equal(findActiveTurnIndex(turns, 35), null);
  });
});

describe("verdict, topic source, and rubric helpers", () => {
  it("maps verdicts to readable labels and colors", () => {
    assert.deepEqual(getVerdictMeta("strong_hire"), {
      label: "Strong hire",
      chipColor: "success",
    });
    assert.deepEqual(getVerdictMeta("lean_no_hire"), {
      label: "Lean no hire",
      chipColor: "warning",
    });
    assert.deepEqual(getVerdictMeta("no_hire"), {
      label: "No hire",
      chipColor: "danger",
    });
  });

  it("maps topic categories to Caliber design tokens", () => {
    assert.equal(getTopicCategoryMeta("resume_deep_dive").label, "From resume");
    assert.equal(getTopicCategoryMeta("jd_technical").label, "From role");
    assert.equal(getTopicCategoryMeta("memory_probe").label, "From memory");
  });

  it("omits null system_design from rubric rows", () => {
    const withoutSd = getRubricItems({
      technical_depth: 4,
      problem_solving: 3,
      communication: 5,
      system_design: null,
    });
    assert.equal(withoutSd.length, 3);

    const withSd = getRubricItems({
      technical_depth: 4,
      problem_solving: 3,
      communication: 5,
      system_design: 4,
    });
    assert.equal(withSd.length, 4);
  });
});
