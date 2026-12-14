import { describe, expect, it } from "vitest";
import {
  FLOW_PAUSE_THRESHOLD_MS,
  FLOW_RADIUS_DESKTOP,
  FLOW_RADIUS_MOBILE,
  clampScrollTop,
  flowScrollTarget,
  flowWindow,
  localGroupScrollTarget,
  pauseGapMs,
  readingLinePx,
} from "./flow";

describe("flow window", () => {
  it("keeps the current sentence and N neighbours on each side", () => {
    expect(FLOW_RADIUS_DESKTOP).toBe(12);
    expect(FLOW_RADIUS_MOBILE).toBe(8);
    expect(flowWindow(208, 100, FLOW_RADIUS_DESKTOP)).toEqual({ start: 88, end: 113 });
    expect(flowWindow(208, 100, FLOW_RADIUS_MOBILE)).toEqual({ start: 92, end: 109 });
  });

  it("clamps the window at both ends of the transcript", () => {
    expect(flowWindow(208, 0, 12)).toEqual({ start: 0, end: 13 });
    expect(flowWindow(208, 207, 12)).toEqual({ start: 195, end: 208 });
    expect(flowWindow(5, 2, 12)).toEqual({ start: 0, end: 5 });
  });

  it("falls back to the first sentence before the playhead resolves", () => {
    expect(flowWindow(208, null, 12)).toEqual({ start: 0, end: 13 });
    expect(flowWindow(0, null, 12)).toEqual({ start: 0, end: 0 });
  });
});

describe("flow scroll target", () => {
  it("puts the reading line at 60% of the viewport", () => {
    expect(readingLinePx(500)).toBe(300);
    expect(readingLinePx(844)).toBeCloseTo(506.4, 5);
  });

  it("centres a sentence on the reading line", () => {
    expect(flowScrollTarget(1_000, 80, 500)).toBe(740);
    expect(flowScrollTarget(0, 80, 500)).toBe(0);
  });

  it("centres an expanded local group on the same line", () => {
    expect(localGroupScrollTarget(600, 400, 500)).toBe(500);
    expect(localGroupScrollTarget(100, 40, 500)).toBe(0);
  });

  it("never scrolls past the end of the content", () => {
    expect(clampScrollTop(900, 1_000, 500)).toBe(500);
    expect(clampScrollTop(-20, 1_000, 500)).toBe(0);
    expect(clampScrollTop(120, 1_000, 500)).toBe(120);
    expect(clampScrollTop(120, 100, 500)).toBe(0);
  });
});

describe("pause gaps", () => {
  it("collapses ordinary sentence gaps", () => {
    expect(pauseGapMs(1_000, 1_500)).toBe(0);
    expect(pauseGapMs(1_000, 1_000 + FLOW_PAUSE_THRESHOLD_MS - 1)).toBe(0);
  });

  it("marks long silences as a pause row", () => {
    expect(pauseGapMs(1_000, 1_000 + FLOW_PAUSE_THRESHOLD_MS)).toBe(
      FLOW_PAUSE_THRESHOLD_MS,
    );
    expect(pauseGapMs(0, 96_200)).toBe(96_200);
  });

  it("ignores invalid timings", () => {
    expect(pauseGapMs(Number.NaN, 2_000)).toBe(0);
    expect(pauseGapMs(2_000, Number.NaN)).toBe(0);
  });
});
