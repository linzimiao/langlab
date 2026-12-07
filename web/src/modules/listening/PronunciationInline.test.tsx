// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AlignmentUnit } from "../../core/types";
import { PronunciationInline, phenomenaForChunk, sentencePhenomena } from "./PronunciationInline";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let container: HTMLDivElement | null = null;
let root: Root | null = null;

const units = [
  {
    id: "sentence-1",
    level: "sentence",
    parent_id: null,
    ordinal: 0,
    start: 0,
    end: 5,
    text: "I am going to go",
    spoken_text: "I'm gonna go",
    phenomenon_kind: null,
    source: "manual",
    confidence: 1,
    is_verified: true,
    word_occurrence_ids: [],
    note: null,
  },
  {
    id: "chunk-1",
    level: "chunk",
    parent_id: "sentence-1",
    ordinal: 0,
    start: 0.2,
    end: 1.4,
    text: "I am",
    spoken_text: null,
    phenomenon_kind: null,
    source: "manual",
    confidence: 1,
    is_verified: true,
    word_occurrence_ids: ["occ-1"],
    note: null,
  },
  {
    id: "chunk-2",
    level: "chunk",
    parent_id: "sentence-1",
    ordinal: 1,
    start: 2.2,
    end: 3.6,
    text: "going to",
    spoken_text: null,
    phenomenon_kind: null,
    source: "manual",
    confidence: 1,
    is_verified: true,
    word_occurrence_ids: ["occ-3", "occ-4"],
    note: null,
  },
  {
    id: "phenomenon-1",
    level: "phenomenon",
    parent_id: "sentence-1",
    ordinal: 0,
    start: 0.25,
    end: 0.8,
    text: "I am",
    spoken_text: "I'm",
    phenomenon_kind: "contraction",
    source: "manual",
    confidence: 1,
    is_verified: true,
    word_occurrence_ids: ["occ-1", "occ-2"],
    note: "缩读",
  },
  {
    id: "phenomenon-2",
    level: "phenomenon",
    parent_id: "sentence-1",
    ordinal: 1,
    start: 2.4,
    end: 3.2,
    text: "going to",
    spoken_text: "gonna",
    phenomenon_kind: "reduction",
    source: "manual",
    confidence: 1,
    is_verified: false,
    word_occurrence_ids: ["occ-3", "occ-4"],
    note: null,
  },
  {
    id: "phenomenon-other",
    level: "phenomenon",
    parent_id: "sentence-2",
    ordinal: 0,
    start: 6,
    end: 7,
    text: "want to",
    spoken_text: "wanna",
    phenomenon_kind: "reduction",
    source: "manual",
    confidence: 1,
    is_verified: true,
    word_occurrence_ids: ["occ-9"],
    note: null,
  },
] as unknown as AlignmentUnit[];

afterEach(() => {
  if (root) act(() => root?.unmount());
  root = null;
  container?.remove();
  container = null;
});

describe("pronunciation data helpers", () => {
  it("selects sentence phenomena in timeline order", () => {
    const result = sentencePhenomena(units, "sentence-1");
    expect(result.map((unit) => unit.id)).toEqual(["phenomenon-1", "phenomenon-2"]);
  });

  it("matches chunk forms by word occurrence and by overlap", () => {
    const sentenceForms = sentencePhenomena(units, "sentence-1");
    expect(phenomenaForChunk(sentenceForms, units[1]).map((unit) => unit.id)).toEqual([
      "phenomenon-1",
    ]);
    expect(phenomenaForChunk(sentenceForms, units[2]).map((unit) => unit.id)).toEqual([
      "phenomenon-2",
    ]);
  });
});

describe("PronunciationInline", () => {
  it("renders oral and standard forms with shared data attributes", () => {
    const onSeek = vi.fn();
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    act(() =>
      root!.render(
        <PronunciationInline
          phenomena={sentencePhenomena(units, "sentence-1")}
          onSeek={onSeek}
          testId="test-inline"
        />,
      ),
    );
    const buttons = container.querySelectorAll<HTMLButtonElement>(
      "[data-testid=test-inline] [data-phenomenon-id]",
    );
    expect(buttons).toHaveLength(2);
    expect(buttons[0].dataset.standard).toBe("I am");
    expect(buttons[0].dataset.spoken).toBe("I'm");
    expect(buttons[1].dataset.standard).toBe("going to");
    expect(buttons[1].dataset.spoken).toBe("gonna");
    act(() => buttons[0].click());
    expect(onSeek).toHaveBeenCalledWith(expect.objectContaining({ id: "phenomenon-1" }));
  });

  it("shows a quiet empty note when a sentence has no phenomena", () => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    act(() =>
      root!.render(<PronunciationInline phenomena={[]} onSeek={vi.fn()} emptyText="暂无标注" />),
    );
    expect(container.querySelector(".pron-empty")?.textContent).toBe("暂无标注");
    expect(container.querySelector("[data-testid=pron-inline]")).toBeNull();
  });
});
