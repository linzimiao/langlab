import { describe, expect, it, vi } from "vitest";
import type { ReadingComparisonSentence, ReadingFoldGroup } from "./types";
import {
  activateSeek,
  nudgeSeek,
  rangeFromComparison,
  rangeFromFold,
  rangeFromReadingFold,
  rangeFromToken,
  type PlayerController,
} from "./seek";
import { buildReadingDemoDocuments } from "../packages/subtitles";

function fakePlayer(loopEnabled = true) {
  return {
    loopEnabled,
    armLoop: vi.fn(),
    clearLoop: vi.fn(),
    seek: vi.fn(),
  } as unknown as PlayerController;
}

const documents = buildReadingDemoDocuments();
const token = documents.faithful.tokens[2];

describe("seek ranges", () => {
  it("derives a word range from a subtitle token", () => {
    const range = rangeFromToken(token);
    expect(range.unitId).toBe(token.id);
    expect(range.start).toBe(token.start_ms / 1000);
    expect(range.end).toBeGreaterThanOrEqual(range.start);
    expect(range.level).toBe("word");
  });

  it("derives a fold range from member tokens", () => {
    const group = documents.clean.fold_groups[0];
    const range = rangeFromFold(group, documents.clean.tokens);
    expect(range).not.toBeNull();
    expect(range!.start).toBeLessThan(range!.end);
    expect(range!.label).toBe(group.label);
  });

  it("derives reading fold and comparison ranges", () => {
    const group: ReadingFoldGroup = {
      id: "g1",
      kind: "filler",
      label: "填充词",
      default_collapsed: false,
      member_token_ids: [],
      leader_token_id: null,
      expanded_text: null,
      parent_group_id: null,
      level: "chunk",
      sentence_id: "s1",
      sentence_ordinal: 1,
      start_ms: 1200,
      end_ms: 1800,
      expand_mode: "hide",
    };
    const sentence: ReadingComparisonSentence = {
      ordinal: 1,
      sentence_id: "s1",
      speaker: "Maya",
      start_ms: 1000,
      end_ms: 3000,
      faithful_text: "Hello",
      clean_text: "Hello",
      written_text: "Hello",
      paraphrases: [],
    };
    expect(rangeFromReadingFold(group)).toMatchObject({ start: 1.2, end: 1.8, level: "chunk" });
    expect(rangeFromComparison(sentence)).toMatchObject({ start: 1, end: 3, level: "sentence" });
  });
});

describe("activateSeek", () => {
  it("arms loop and seeks when loop is enabled", () => {
    const player = fakePlayer(true);
    const range = rangeFromToken(token);
    activateSeek(player, range);
    expect(player.armLoop).toHaveBeenCalledWith(range);
    expect(player.seek).toHaveBeenCalledWith(range.start, { play: true });
    expect(player.clearLoop).not.toHaveBeenCalled();
  });

  it("performs a plain seek when loop is disabled", () => {
    const player = fakePlayer(false);
    const range = rangeFromToken(token);
    activateSeek(player, range);
    expect(player.clearLoop).toHaveBeenCalled();
    expect(player.armLoop).not.toHaveBeenCalled();
    expect(player.seek).toHaveBeenCalledWith(range.start, { play: true });
  });

  it("can seek without playing", () => {
    const player = fakePlayer(true);
    activateSeek(player, rangeFromToken(token), { play: false });
    expect(player.seek).toHaveBeenCalledWith(token.start_ms / 1000, { play: false });
  });
});

describe("nudgeSeek", () => {
  const loop = { unitId: "u1", label: "line", level: "sentence" as const, start: 10, end: 20 };

  function nudgePlayer(time: number, loopEnabled = true) {
    return {
      time,
      loop,
      loopEnabled,
      seekBy: vi.fn(),
    } as unknown as PlayerController;
  }

  it("keeps the loop when the nudge stays inside the window", () => {
    const player = nudgePlayer(12);
    nudgeSeek(player, 5);
    expect(player.seekBy).toHaveBeenCalledWith(5, { loop });
  });

  it("clears the loop when the nudge leaves the window", () => {
    const player = nudgePlayer(18);
    nudgeSeek(player, 5);
    expect(player.seekBy).toHaveBeenCalledWith(5, { loop: null });

    const backward = nudgePlayer(12);
    nudgeSeek(backward, -10);
    expect(backward.seekBy).toHaveBeenCalledWith(-10, { loop: null });
  });

  it("clears the loop when looping is switched off", () => {
    const player = nudgePlayer(12, false);
    nudgeSeek(player, 2);
    expect(player.seekBy).toHaveBeenCalledWith(2, { loop: null });
  });
});
