import { describe, expect, it } from "vitest";
import { buildLocalStructure } from "./flow";
import type { TreeNode } from "./types";

function node(overrides: Partial<TreeNode>): TreeNode {
  return {
    uid: "node",
    parentUid: null,
    level: "sentence",
    ordinal: 0,
    stableKey: "key",
    startMs: 0,
    endMs: 1000,
    charStart: 0,
    charEnd: 10,
    text: "text",
    label: null,
    definitionRef: null,
    definition: null,
    virtual: false,
    overlayId: null,
    ...overrides,
  };
}

function tree(): Map<string, TreeNode[]> {
  const chunks = [
    node({ uid: "c1", parentUid: "s1", level: "chunk", ordinal: 0, startMs: 1000, endMs: 2000 }),
    node({ uid: "c2", parentUid: "s1", level: "chunk", ordinal: 1, startMs: 2000, endMs: 3000 }),
  ];
  const words = [
    node({ uid: "w1", parentUid: "c1", level: "word", ordinal: 0, startMs: 1000, endMs: 1500 }),
    node({ uid: "w2", parentUid: "c1", level: "word", ordinal: 1, startMs: 1500, endMs: 2000 }),
  ];
  return new Map([
    ["s1", chunks],
    ["c1", words],
    ["c2", []],
  ]);
}

describe("buildLocalStructure", () => {
  it("returns nothing for a missing sentence", () => {
    expect(buildLocalStructure(tree(), null, 1200)).toEqual({
      chunks: [],
      currentChunkUid: null,
      aboveChunks: [],
      belowChunks: [],
      words: [],
      currentWordUid: null,
    });
  });

  it("expands chunks of the current sentence and words of the current chunk", () => {
    const local = buildLocalStructure(tree(), "s1", 1600);
    expect(local.chunks.map((chunk) => chunk.uid)).toEqual(["c1", "c2"]);
    expect(local.currentChunkUid).toBe("c1");
    expect(local.aboveChunks).toEqual([]);
    expect(local.belowChunks.map((chunk) => chunk.uid)).toEqual(["c1", "c2"]);
    expect(local.words.map((word) => word.uid)).toEqual(["w1", "w2"]);
    expect(local.currentWordUid).toBe("w2");
  });

  it("splits chunks above and below the current chunk", () => {
    const local = buildLocalStructure(tree(), "s1", 2500);
    expect(local.currentChunkUid).toBe("c2");
    expect(local.aboveChunks.map((chunk) => chunk.uid)).toEqual(["c1"]);
    expect(local.belowChunks.map((chunk) => chunk.uid)).toEqual(["c2"]);
    expect(local.words).toEqual([]);
    expect(local.currentWordUid).toBeNull();
  });

  it("uses half-open word ranges at the word end", () => {
    const local = buildLocalStructure(tree(), "s1", 1500);
    expect(local.currentWordUid).toBe("w2");
  });
});
