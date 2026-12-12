import { describe, expect, it } from "vitest";
import { activeSentence, activeToken, buildTimedTokens } from "./timing";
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

  it("keeps the API interpolated flag on tokens that already carry times", () => {
    const tokens = buildTimedTokens(
      [
        token({
          uid: "seed",
          startMs: 10_100,
          endMs: 10_400,
          timingSource: "seed_interpolated",
          interpolated: true,
        }),
      ],
      new Map([["sentence-1", sentence()]]),
    );
    expect(tokens[0].fromMs).toBe(10_100);
    expect(tokens[0].toMs).toBe(10_400);
    expect(tokens[0].interpolated).toBe(true);
  });
});

describe("activeSentence", () => {
  const ordered = [
    { uid: "s1", startMs: 1000, endMs: 2000 },
    { uid: "s2", startMs: 2500, endMs: 3000 },
  ];

  it("marks the first sentence as upcoming before its start", () => {
    expect(activeSentence(ordered, 0)).toEqual({ sentence: ordered[0], status: "upcoming" });
    expect(activeSentence(ordered, 999)).toEqual({ sentence: ordered[0], status: "upcoming" });
  });

  it("uses half-open ranges and moves to tail at the exact end", () => {
    expect(activeSentence(ordered, 1000)).toEqual({ sentence: ordered[0], status: "active" });
    expect(activeSentence(ordered, 1999)).toEqual({ sentence: ordered[0], status: "active" });
    expect(activeSentence(ordered, 2000)).toEqual({ sentence: ordered[0], status: "tail" });
    expect(activeSentence(ordered, 2120)).toEqual({ sentence: ordered[0], status: "tail" });
  });

  it("shows a gap once the tail window expires and inside long gaps", () => {
    expect(activeSentence(ordered, 2121)).toEqual({ sentence: null, status: "gap" });
    expect(activeSentence(ordered, 2499)).toEqual({ sentence: null, status: "gap" });
  });

  it("chooses the last sentence whose start is at or before t", () => {
    expect(activeSentence(ordered, 2500)).toEqual({ sentence: ordered[1], status: "active" });
    expect(activeSentence(ordered, 3000)).toEqual({ sentence: ordered[1], status: "tail" });
    expect(activeSentence(ordered, 3120)).toEqual({ sentence: ordered[1], status: "tail" });
    expect(activeSentence(ordered, 3121)).toEqual({ sentence: null, status: "gap" });
  });

  it("returns a gap for an empty transcript", () => {
    expect(activeSentence([], 10)).toEqual({ sentence: null, status: "gap" });
  });
});

describe("activeToken", () => {
  const tokens = [
    { uid: "a", fromMs: 1000, toMs: 1500 },
    { uid: "b", fromMs: 1500, toMs: 1800 },
  ];

  it("matches half-open word ranges", () => {
    expect(activeToken(tokens, 999)).toBeNull();
    expect(activeToken(tokens, 1000)?.uid).toBe("a");
    expect(activeToken(tokens, 1499)?.uid).toBe("a");
    expect(activeToken(tokens, 1500)?.uid).toBe("b");
    expect(activeToken(tokens, 1800)).toBeNull();
  });
});
