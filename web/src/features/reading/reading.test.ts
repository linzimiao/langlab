import { describe, expect, it } from "vitest";
import type { ReadingFoldGroup } from "../../core/types";
import {
  buildFoldTree,
  defaultCollapsedForLayer,
  groupsBySentence,
  toggleId,
} from "./reading";

function group(
  id: string,
  kind: string,
  sentenceId = "sentence-1",
  overrides: Partial<ReadingFoldGroup> = {},
): ReadingFoldGroup {
  return {
    id,
    kind,
    label: kind,
    default_collapsed: false,
    member_token_ids: ["token-1"],
    leader_token_id: "token-1",
    expanded_text: null,
    parent_group_id: null,
    level: "token",
    sentence_id: sentenceId,
    sentence_ordinal: 1,
    start_ms: 0,
    end_ms: 100,
    expand_mode: "hide",
    ...overrides,
  };
}

describe("reading fold helpers", () => {
  const groups = [
    group("sentence", "syntax", "sentence-1", { level: "sentence", start_ms: 0, end_ms: 3000 }),
    group("chunk", "syntax", "sentence-1", {
      level: "chunk",
      parent_group_id: "sentence",
      start_ms: 0,
      end_ms: 1200,
    }),
    group("filler", "filler", "sentence-2", { start_ms: 4000, end_ms: 4100 }),
    group("contraction", "contraction", "sentence-1", {
      parent_group_id: "sentence",
      start_ms: 1300,
      end_ms: 1500,
    }),
  ];

  it("collapses hidden groups only in clean and written layers", () => {
    expect(defaultCollapsedForLayer(groups, "faithful")).toEqual([]);
    expect(defaultCollapsedForLayer(groups, "clean")).toEqual(["filler"]);
    expect(defaultCollapsedForLayer(groups, "written")).toEqual(["filler"]);
  });

  it("builds a parent-before-child tree", () => {
    const tree = buildFoldTree(groups);
    expect(tree.map((node) => node.group.id)).toEqual(["sentence", "filler"]);
    expect(tree[0].children.map((node) => node.group.id)).toEqual(["chunk", "contraction"]);
  });

  it("groups folds by sentence ordinal", () => {
    const bySentence = groupsBySentence(groups);
    expect(bySentence.map((item) => item.ordinal)).toEqual([1, 1]);
    expect(bySentence[0].groups.map((item) => item.id)).toEqual(["sentence", "chunk", "contraction"]);
    expect(bySentence[1].groups.map((item) => item.id)).toEqual(["filler"]);
  });

  it("toggles ids without mutating", () => {
    const ids = ["a", "b"];
    expect(toggleId(ids, "b")).toEqual(["a"]);
    expect(toggleId(ids, "c")).toEqual(["a", "b", "c"]);
    expect(ids).toEqual(["a", "b"]);
  });
});
