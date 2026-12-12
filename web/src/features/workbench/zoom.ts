import { MAX_ZOOM, MIN_ZOOM, screenToWorld } from "./layout";
import type { LayoutNode } from "./layout";
import type { Viewport } from "./types";

export const WHEEL_LINE_HEIGHT = 16;
const FRAME_MIN_FACTOR = 0.85;
const FRAME_MAX_FACTOR = 1.18;

export function normalizeWheelDelta(
  deltaY: number,
  deltaMode: number,
  viewportHeight: number,
): number {
  if (deltaMode === 1) return deltaY * WHEEL_LINE_HEIGHT;
  if (deltaMode === 2) return deltaY * viewportHeight;
  return deltaY;
}

export function zoomFactor(deltaY: number): number {
  return Math.min(FRAME_MAX_FACTOR, Math.max(FRAME_MIN_FACTOR, Math.exp(-deltaY * 0.0015)));
}

export function clampZoom(zoom: number): number {
  return Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, zoom));
}

export function zoomAt(
  viewport: Viewport,
  screenX: number,
  screenY: number,
  width: number,
  height: number,
  factor: number,
): Viewport {
  const zoom = clampZoom(viewport.zoom * factor);
  if (zoom === viewport.zoom) return viewport;
  const world = screenToWorld(screenX, screenY, viewport, width, height);
  return {
    zoom,
    cx: world.x - (screenX - width / 2) / zoom,
    cy: world.y - (screenY - height / 2) / zoom,
  };
}

export function centerViewportOn(layout: LayoutNode, zoom: number): Viewport {
  return {
    cx: layout.x + layout.w / 2,
    cy: layout.y,
    zoom: clampZoom(zoom),
  };
}

export function clampFrameFactor(factor: number): number {
  return Math.min(FRAME_MAX_FACTOR, Math.max(FRAME_MIN_FACTOR, factor));
}

export function isLayoutVisible(
  layout: LayoutNode,
  viewport: Viewport,
  width: number,
  height: number,
  padding = 0,
): boolean {
  if (width <= 0 || height <= 0) return false;
  const left = width / 2 + (layout.x - viewport.cx) * viewport.zoom;
  const right = width / 2 + (layout.x + layout.w - viewport.cx) * viewport.zoom;
  const top = height / 2 + (layout.y - layout.h / 2 - viewport.cy) * viewport.zoom;
  const bottom = height / 2 + (layout.y + layout.h / 2 - viewport.cy) * viewport.zoom;
  return right >= padding && left <= width - padding && bottom >= padding && top <= height - padding;
}

export function screenPointInViewport(
  layout: LayoutNode,
  viewport: Viewport,
  width: number,
  height: number,
): { x: number; y: number } {
  return {
    x: width / 2 + (layout.x + layout.w / 2 - viewport.cx) * viewport.zoom,
    y: height / 2 + (layout.y - viewport.cy) * viewport.zoom,
  };
}
