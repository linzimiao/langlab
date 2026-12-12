import { describe, expect, it } from "vitest";
import type { LayoutNode } from "./layout";
import type { Viewport } from "./types";
import {
  centerViewportOn,
  clampFrameFactor,
  clampZoom,
  isLayoutVisible,
  normalizeWheelDelta,
  screenPointInViewport,
  zoomAt,
  zoomFactor,
} from "./zoom";

function layout(overrides: Partial<LayoutNode> = {}): LayoutNode {
  return {
    x: 100,
    y: 200,
    w: 300,
    h: 60,
    rank: 2,
    branch: 0,
    chapterUid: null,
    childCount: 0,
    node: { uid: "n" } as LayoutNode["node"],
    ...overrides,
  };
}

describe("wheel normalization", () => {
  it("normalizes pixels, lines and pages", () => {
    expect(normalizeWheelDelta(120, 0, 800)).toBe(120);
    expect(normalizeWheelDelta(3, 1, 800)).toBe(48);
    expect(normalizeWheelDelta(1, 2, 800)).toBe(800);
  });

  it("clamps one event to 0.85–1.18 and is symmetric around zero", () => {
    expect(zoomFactor(0)).toBe(1);
    expect(zoomFactor(10_000)).toBe(0.85);
    expect(zoomFactor(-10_000)).toBe(1.18);
    expect(zoomFactor(-100) * zoomFactor(100)).toBeCloseTo(1, 5);
    expect(clampFrameFactor(3)).toBe(1.18);
    expect(clampFrameFactor(0.1)).toBe(0.85);
  });
});

describe("zoomAt", () => {
  const viewport: Viewport = { cx: 400, cy: 300, zoom: 1 };
  const width = 1200;
  const height = 800;

  it("keeps the world point under the pointer within two pixels", () => {
    const screenX = 910;
    const screenY = 240;
    const before = {
      x: viewport.cx + (screenX - width / 2) / viewport.zoom,
      y: viewport.cy + (screenY - height / 2) / viewport.zoom,
    };
    const next = zoomAt(viewport, screenX, screenY, width, height, 1.18);
    const after = {
      x: width / 2 + (before.x - next.cx) * next.zoom,
      y: height / 2 + (before.y - next.cy) * next.zoom,
    };
    expect(Math.abs(after.x - screenX)).toBeLessThanOrEqual(2);
    expect(Math.abs(after.y - screenY)).toBeLessThanOrEqual(2);
    expect(next.zoom).toBeCloseTo(1.18);
  });

  it("clamps at MIN_ZOOM and MAX_ZOOM", () => {
    const max = zoomAt({ cx: 0, cy: 0, zoom: 3.9 }, 600, 400, width, height, 2);
    expect(max.zoom).toBe(4);
    const min = zoomAt({ cx: 0, cy: 0, zoom: 0.2 }, 600, 400, width, height, 0.5);
    expect(min.zoom).toBe(0.18);
    const pinned = zoomAt({ cx: 0, cy: 0, zoom: 4 }, 600, 400, width, height, 2);
    expect(pinned).toEqual({ cx: 0, cy: 0, zoom: 4 });
    expect(clampZoom(9)).toBe(4);
    expect(clampZoom(0.01)).toBe(0.18);
  });

  it("only changes viewport fields", () => {
    const next = zoomAt(viewport, 300, 500, width, height, 0.9);
    expect(Object.keys(next).sort()).toEqual(["cx", "cy", "zoom"]);
  });
});

describe("docking helpers", () => {
  it("centers the node rect when a dock zoom is applied", () => {
    const next = centerViewportOn(layout({ x: 100, y: 200, w: 300 }), 1.5);
    expect(next).toEqual({ cx: 250, cy: 200, zoom: 1.5 });
    expect(centerViewportOn(layout(), 8).zoom).toBe(4);
  });

  it("detects whether the node rect is inside the viewport", () => {
    const viewport: Viewport = { cx: 250, cy: 200, zoom: 1 };
    expect(isLayoutVisible(layout(), viewport, 1200, 800)).toBe(true);
    const point = screenPointInViewport(layout(), viewport, 1200, 800);
    expect(point).toEqual({ x: 600, y: 400 });
    expect(isLayoutVisible(layout(), { cx: 10_000, cy: 200, zoom: 1 }, 1200, 800)).toBe(false);
    expect(isLayoutVisible(layout(), viewport, 0, 0)).toBe(false);
  });
});
