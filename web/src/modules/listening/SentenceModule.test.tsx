// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AlignmentUnit, Cue } from "../../core/types";
import { SentenceModule } from "./SentenceModule";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let container: HTMLDivElement | null = null;
let root: Root | null = null;

Element.prototype.scrollTo = vi.fn() as unknown as Element["scrollTo"];

const units = [
  {
    id: "phenomenon-1",
    level: "phenomenon",
    parent_id: "cue-1",
    start: 0.1,
    end: 0.6,
    text: "Welcome",
    spoken_text: "Welc'm",
    phenomenon_kind: "reduction",
    word_occurrence_ids: ["occ-1"],
    note: "弱读",
  },
  {
    id: "chunk-1",
    level: "chunk",
    parent_id: "cue-1",
    start: 0,
    end: 1,
    text: "Welcome back",
    spoken_text: null,
    phenomenon_kind: null,
    word_occurrence_ids: ["occ-1", "occ-2"],
    note: null,
  },
] as unknown as AlignmentUnit[];

const cues = [
  {
    id: "cue-1",
    start: 0,
    end: 2,
    text: "Welcome back",
    spoken_text: "Welcome back",
    words: [],
  },
  {
    id: "cue-2",
    start: 2,
    end: 4,
    text: "to the show",
    spoken_text: "to the show",
    words: [],
  },
] as unknown as Cue[];

function render(overrides: Record<string, unknown> = {}) {
  const handlers = {
    onModeChange: vi.fn(),
    onFollowChange: vi.fn(),
    onManualInteract: vi.fn(),
    onSeekCue: vi.fn(),
    onOpenDetails: vi.fn(),
    onSeekUnit: vi.fn(),
  };
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  act(() =>
    root!.render(
      <SentenceModule
        cues={cues}
        mode="dual"
        activeCueId="cue-2"
        follow
        {...handlers}
        {...overrides}
      />,
    ),
  );
  return handlers;
}

afterEach(() => {
  if (root) act(() => root?.unmount());
  root = null;
  container?.remove();
  container = null;
});

describe("SentenceModule", () => {
  it("shows only the sentence transcript by default and highlights the active row", () => {
    render();
    expect(container?.querySelector("[data-testid=sentence-list]")).not.toBeNull();
    expect(container?.querySelector("[data-testid=sentence-full]")).toBeNull();
    expect(container?.querySelector(".sentence-row.active .sentence-text")?.textContent).toBe("to the show");
  });

  it("toggles the folded full-text view", () => {
    const handlers = render();
    const toggle = container?.querySelector<HTMLButtonElement>("[data-testid=transcript-full-toggle]");
    act(() => toggle?.click());
    expect(container?.querySelector("[data-testid=sentence-full]")).not.toBeNull();
    expect(container?.querySelector("[data-testid=sentence-list]")).toBeNull();
    act(() => container?.querySelector<HTMLButtonElement>("[data-testid=transcript-full-toggle]")?.click());
    expect(container?.querySelector("[data-testid=sentence-list]")).not.toBeNull();
    expect(handlers.onModeChange).not.toHaveBeenCalled();
  });

  it("seeks to a cue and opens its details from the row controls", () => {
    const handlers = render();
    act(() => container?.querySelector<HTMLButtonElement>(".sentence-row .sentence-seek")?.click());
    expect(handlers.onSeekCue).toHaveBeenCalledWith(cues[0]);
    act(() => container?.querySelector<HTMLButtonElement>(".sentence-row .sentence-detail")?.click());
    expect(handlers.onOpenDetails).toHaveBeenCalledWith(cues[0]);
  });

  it("expands inline pronunciation and shares the same forms with chunk rows", () => {
    const handlers = render({ units });
    const toggle = container?.querySelector<HTMLButtonElement>("[data-testid=sentence-pron-toggle]");
    expect(toggle?.textContent).toContain("发音 1");
    act(() => toggle?.click());

    const inline = container?.querySelector("[data-testid=sentence-pron-inline] [data-phenomenon-id]");
    expect(inline?.getAttribute("data-standard")).toBe("Welcome");
    expect(inline?.getAttribute("data-spoken")).toBe("Welc'm");

    const chunkRow = container?.querySelector("[data-testid=chunk-pron-row]");
    expect(chunkRow?.textContent).toContain("Welcome back");
    const chunkForm = chunkRow?.querySelector("[data-testid=chunk-pron-inline] [data-phenomenon-id]");
    expect(chunkForm?.getAttribute("data-standard")).toBe("Welcome");
    expect(chunkForm?.getAttribute("data-spoken")).toBe("Welc'm");
    act(() => chunkForm?.dispatchEvent(new MouseEvent("click", { bubbles: true })));
    expect(handlers.onSeekUnit).toHaveBeenCalledWith(expect.objectContaining({ id: "phenomenon-1" }));

    act(() => toggle?.click());
    expect(container?.querySelector("[data-testid=sentence-pron-panel]")).toBeNull();
  });

  it("reports follow toggle changes", () => {
    const handlers = render();
    const toggle = container?.querySelector<HTMLInputElement>("[data-testid=follow-toggle]");
    act(() => toggle?.click());
    expect(handlers.onFollowChange).toHaveBeenCalledWith(false);
  });
});
