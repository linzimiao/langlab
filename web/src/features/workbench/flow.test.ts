import { describe, expect, it } from "vitest";
import {
  FLOW_MAX_BLOCKS,
  FLOW_PX_PER_MS,
  flowPinOffset,
  flowScrollTop,
  flowTopAt,
  localStructureShift,
  readingLinePx,
  virtualWindow,
} from "./flow";

describe("flow geometry", () => {
  it("puts the reading line at 60% of the container", () => {
    expect(readingLinePx(500)).toBe(300);
    expect(readingLinePx(844)).toBeCloseTo(506.4, 5);
  });

  it("maps sentence start to the reading line at its entry", () => {
    expect(flowTopAt(10_000, 10_000, 500)).toBe(300);
    expect(flowTopAt(10_000, 12_000, 500)).toBe(300 - 120);
    expect(flowTopAt(10_000, 12_000, 500)).toBeCloseTo(300 - 2_000 * FLOW_PX_PER_MS, 5);
  });

  it("follows the playhead with 60px per second", () => {
    expect(flowScrollTop(20_000)).toBe(1_200);
    expect(flowScrollTop(0)).toBe(0);
    expect(flowPinOffset(10_000, 12_000)).toBe(120);
  });

  it("pushes the next sentence below the paused local structure", () => {
    expect(localStructureShift(470, [])).toBe(0);
    expect(localStructureShift(470, [520, 640])).toBe(0);
    expect(localStructureShift(470, [450, 640])).toBe(28);
    expect(localStructureShift(470, [400, 410])).toBe(78);
  });
});

describe("virtualWindow", () => {
  it("keeps at most 80 blocks around the active sentence", () => {
    const window = virtualWindow(1000, 500, null);
    expect(window.end - window.start).toBe(FLOW_MAX_BLOCKS);
    expect(window.start).toBeLessThanOrEqual(500);
    expect(window.end).toBeGreaterThan(500);
  });

  it("follows the manual scroll anchor when following is off", () => {
    expect(virtualWindow(1000, 500, 100)).toEqual({ start: 60, end: 140 });
  });

  it("keeps a far-away selection inside the window", () => {
    const window = virtualWindow(1000, 10, null, 900);
    expect(window.start).toBeLessThanOrEqual(900);
    expect(window.end).toBeGreaterThan(900);
    expect(window.end - window.start).toBe(FLOW_MAX_BLOCKS);
  });

  it("renders all blocks for short transcripts", () => {
    expect(virtualWindow(50, 10, null)).toEqual({ start: 0, end: 50 });
    expect(virtualWindow(0, null, null)).toEqual({ start: 0, end: 0 });
  });
});
