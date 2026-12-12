import { describe, expect, it } from "vitest";
import { canLoop, canSeek, nodeTiming, resolveSelectionLoop } from "./selection";
import type { SelectionState, TreeNode } from "./types";

function node(overrides: Partial<TreeNode> = {}): TreeNode {
  return {
    uid: "node-1",
    parentUid: "chunk-1",
    level: "word",
    ordinal: 0,
    stableKey: "node-1",
    startMs: 1_000,
    endMs: 1_400,
    charStart: 0,
    charEnd: 4,
    text: "word",
    label: null,
    definitionRef: null,
    definition: null,
    virtual: false,
    overlayId: null,
    ...overrides,
  };
}

function selection(uid: string): SelectionState {
  return {
    targetIds: [uid],
    ranges: { [uid]: { startMs: 1_000, endMs: 1_400 } },
    mode: "single",
    contentVersionId: "version-1",
    source: "canvas",
  };
}

describe("node timing", () => {
  it("treats timed structural nodes as own timing", () => {
    const value = nodeTiming(node());
    expect(value.kind).toBe("own");
    expect(canSeek(value)).toBe(true);
    expect(canLoop(value)).toBe(true);
  });

  it("gives morphemes and letter clusters inherited timing", () => {
    const morpheme = nodeTiming(node({ level: "morpheme", parentUid: "word-7" }));
    const cluster = nodeTiming(node({ level: "letter_cluster", parentUid: "word-7" }));
    expect(morpheme.kind).toBe("inherited");
    expect(morpheme.parentWordUid).toBe("word-7");
    expect(canSeek(morpheme)).toBe(true);
    expect(canLoop(morpheme)).toBe(false);
    expect(canLoop(cluster)).toBe(false);
  });

  it("marks nodes without a valid range as timeless", () => {
    const empty = nodeTiming(node({ startMs: null, endMs: null }));
    const zero = nodeTiming(node({ startMs: 1_000, endMs: 1_000 }));
    expect(empty.kind).toBe("none");
    expect(zero.kind).toBe("none");
    expect(canSeek(empty)).toBe(false);
    expect(canLoop(empty)).toBe(false);
    expect(canLoop(zero)).toBe(false);
  });
});

describe("resolveSelectionLoop", () => {
  const nodes = new Map<string, TreeNode>([
    ["word-1", node({ uid: "word-1" })],
    ["morpheme-1", node({ uid: "morpheme-1", level: "morpheme" })],
    [
      "virtual-1",
      node({ uid: "virtual-1", level: "paragraph", startMs: null, endMs: null, virtual: true }),
    ],
  ]);

  it("returns the exact own range for a timed node", () => {
    expect(resolveSelectionLoop(selection("word-1"), nodes)).toEqual({
      ok: true,
      uid: "word-1",
      startMs: 1_000,
      endMs: 1_400,
    });
  });

  it("never loops inherited or timeless nodes", () => {
    expect(resolveSelectionLoop(selection("morpheme-1"), nodes)).toEqual({
      ok: false,
      reason: "inherited",
    });
    expect(resolveSelectionLoop(selection("virtual-1"), nodes)).toEqual({
      ok: false,
      reason: "timeless",
    });
    expect(resolveSelectionLoop(selection("gone"), nodes)).toEqual({
      ok: false,
      reason: "missing",
    });
    expect(resolveSelectionLoop(null, nodes)).toEqual({ ok: false, reason: "empty" });
  });
});
