import { describe, expect, it } from "vitest";
import { buildTimedTokens } from "./timing";
import type { TranscriptToken, TreeNode } from "./types";

function sentence(overrides: Partial<TreeNode> = {}): TreeNode {
  return {
    uid: "sentence-1",
    parentUid: "paragraph-1",
    level: "sentence",
    ordinal: 0,
    stableKey: "sentence-1",
    startMs: 10_000,
    endMs: 12_000,
    charStart: 0,
    charEnd: 20,
    text: "0123456789abcdefghij",
    label: null,
    definitionRef: null,
    definition: null,
    virtual: false,
    overlayId: null,
    noteCount: 0,
    masked: false,
    ...overrides,
  };
}

function token(overrides: Partial<TranscriptToken>): TranscriptToken {
  return {
    uid: "token-1",
    sentenceUid: "sentence-1",
    text: "01234",
    startMs: null,
    endMs: null,
    charStart: 0,
    charEnd: 5,
    ...overrides,
  };
}

describe("buildTimedTokens", () => {
  it("keeps original word anchors when present", () => {
    const tokens = buildTimedTokens(
      [token({ startMs: 10_100, endMs: 10_400 })],
      new Map([["sentence-1", sentence()]]),
    );
    expect(tokens[0].fromMs).toBe(10_100);
    expect(tokens[0].toMs).toBe(10_400);
    expect(tokens[0].interpolated).toBe(false);
  });

  it("interpolates missing word times from character position inside the sentence", () => {
    const tokens = buildTimedTokens(
      [
        token({ uid: "a", charStart: 0, charEnd: 5 }),
        token({ uid: "b", charStart: 5, charEnd: 10, text: "56789" }),
      ],
      new Map([["sentence-1", sentence()]]),
    );
    expect(tokens.map((item) => [item.fromMs, item.toMs])).toEqual([
      [10_000, 10_500],
      [10_500, 11_000],
    ]);
    expect(tokens.every((item) => item.interpolated)).toBe(true);
  });

  it("falls back to zero when the sentence has no time range and sorts by start", () => {
    const tokens = buildTimedTokens(
      [
        token({ uid: "late", sentenceUid: "sentence-2", startMs: 20, endMs: 30 }),
        token({ uid: "early", sentenceUid: "sentence-2", startMs: 5, endMs: 10 }),
      ],
      new Map([["sentence-2", sentence({ uid: "sentence-2", startMs: null, endMs: null })]]),
    );
    expect(tokens.map((item) => item.uid)).toEqual(["early", "late"]);
    expect(tokens.every((item) => item.interpolated === false)).toBe(true);
  });
});
