// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ListeningHintDock } from "./ListeningHintDock";
import type { ListeningHintSnapshot } from "./hints";

vi.mock("../../core/api", () => ({
  api: {
    hintStates: vi.fn(() => Promise.resolve({ items: [] })),
    saveHintState: vi.fn(() => Promise.resolve({})),
  },
}));

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let container: HTMLDivElement | null = null;
let root: Root | null = null;

const snapshot: ListeningHintSnapshot = {
  ready: true,
  replayCount: 0,
  replayText: null,
  quizAnswered: 0,
  quizCorrect: 0,
  stalled: false,
  error: null,
};

function renderDock(onAction = vi.fn()) {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  act(() =>
    root!.render(
      <ListeningHintDock contentItemId="segment-1" snapshot={snapshot} onAction={onAction} />,
    ),
  );
  return onAction;
}

function panel(): HTMLElement | null {
  return container?.querySelector("[data-testid=hint-panel]") ?? null;
}

beforeEach(() => {
  window.localStorage.clear();
});

afterEach(() => {
  if (root) act(() => root?.unmount());
  root = null;
  container?.remove();
  container = null;
  vi.useRealTimers();
});

describe("ListeningHintDock", () => {
  it("opens from the FAB, shows a hint with why details and persists close state", () => {
    renderDock();
    expect(container?.querySelector("[data-testid=hint-fab]")?.textContent).toContain("1");
    act(() => container?.querySelector<HTMLButtonElement>("[data-testid=hint-fab]")?.click());
    expect(panel()).not.toBeNull();
    expect(container?.querySelector("[data-testid=hint-card]")?.getAttribute("data-hint-key")).toBe(
      "first_visit",
    );
    expect(container?.querySelector(".hint-why summary")?.textContent).toBe("为什么");
    expect(container?.querySelector(".hint-why p")?.textContent).toContain("先整体后局部");

    act(() => container?.querySelector<HTMLButtonElement>("[data-testid=hint-close]")?.click());
    expect(panel()).toBeNull();
    const stored = JSON.parse(window.localStorage.getItem("langlab.hints.listening.segment-1") ?? "{}");
    expect(typeof stored.closedAt).toBe("string");
    expect(stored.states.first_visit.status).toBe("seen");
    expect(Date.parse(stored.states.first_visit.cooldown_until)).toBeGreaterThan(Date.now());
  });

  it("dismisses one card without showing it again", () => {
    renderDock();
    act(() => container?.querySelector<HTMLButtonElement>("[data-testid=hint-fab]")?.click());
    act(() => container?.querySelector<HTMLButtonElement>(".hint-dismiss")?.click());
    expect(container?.querySelector("[data-testid=hint-card]")).toBeNull();
    expect(container?.querySelector("[data-testid=hint-empty]")).not.toBeNull();
    const stored = JSON.parse(window.localStorage.getItem("langlab.hints.listening.segment-1") ?? "{}");
    expect(stored.states.first_visit.status).toBe("dismissed");
  });

  it("keeps 怎么练 to three short practice cards with executable actions", () => {
    const onAction = renderDock();
    act(() => container?.querySelector<HTMLButtonElement>("[data-testid=hint-fab]")?.click());
    act(() => container?.querySelector<HTMLButtonElement>("[data-testid=hint-tab-practice]")?.click());
    const actions = container?.querySelectorAll<HTMLButtonElement>(
      "[data-testid=hint-practice-action]",
    );
    expect(actions).toHaveLength(3);
    act(() => actions?.[0].click());
    expect(onAction).toHaveBeenCalledWith("play_blind");
    expect(panel()).toBeNull();
  });

  it("does not repeat the seen hint after closing", () => {
    renderDock();
    act(() => container?.querySelector<HTMLButtonElement>("[data-testid=hint-fab]")?.click());
    act(() => container?.querySelector<HTMLButtonElement>("[data-testid=hint-close]")?.click());
    act(() => container?.querySelector<HTMLButtonElement>("[data-testid=hint-fab]")?.click());
    expect(container?.querySelector("[data-testid=hint-empty]")).not.toBeNull();
    expect(container?.querySelector("[data-testid=hint-card]")).toBeNull();
  });

  it("auto-opens once on a first visit after the short delay", async () => {
    vi.useFakeTimers();
    renderDock();
    await act(async () => {
      await Promise.resolve();
    });
    expect(panel()).toBeNull();
    act(() => {
      vi.advanceTimersByTime(1500);
    });
    expect(panel()).not.toBeNull();
    expect(container?.querySelector("[data-testid=hint-card]")).not.toBeNull();
  });
});
