import { describe, expect, it } from "vitest";
import {
  LEVEL_LABEL,
  LEVEL_RANK,
  LOD_BANDS,
  STRUCTURAL_LEVELS,
  buildWorld,
  formatClock,
  isStructuralLevel,
  mainZoomForLevel,
  nodeTitle,
  projectWorld,
} from "./layout";
import type { TreeNode } from "./types";

function node(overrides: Partial<TreeNode> & Pick<TreeNode, "uid" | "level">): TreeNode {
  return {
    parentUid: null,
    ordinal: 0,
    stableKey: overrides.uid,
    startMs: 0,
    endMs: 1_000,
    charStart: null,
    charEnd: null,
    text: null,
    label: null,
    definitionRef: null,
    definition: null,
    virtual: false,
    overlayId: null,
    ...overrides,
  };
}

describe("structural levels", () => {
  it("has exactly the eight structural levels and no summary", () => {
    expect(STRUCTURAL_LEVELS).toEqual([
      "material",
      "chapter",
      "paragraph",
      "sentence",
      "chunk",
      "word",
      "morpheme",
      "letter_cluster",
    ]);
    expect(STRUCTURAL_LEVELS).not.toContain("summary");
    expect(isStructuralLevel("summary")).toBe(false);
    expect(isStructuralLevel("morpheme")).toBe(true);
  });

  it("ranks the L4 axes side by side at rank 6", () => {
    expect(LEVEL_RANK.material).toBe(0);
    expect(LEVEL_RANK.chapter).toBe(1);
    expect(LEVEL_RANK.paragraph).toBe(2);
    expect(LEVEL_RANK.sentence).toBe(3);
    expect(LEVEL_RANK.chunk).toBe(4);
    expect(LEVEL_RANK.word).toBe(5);
    expect(LEVEL_RANK.morpheme).toBe(6);
    expect(LEVEL_RANK.letter_cluster).toBe(6);
    expect(Object.keys(LEVEL_RANK).sort()).toEqual([...STRUCTURAL_LEVELS].sort());
    expect(LEVEL_LABEL.morpheme).toBe("词素");
    expect(LEVEL_LABEL.letter_cluster).toBe("字母组合");
  });

  it("starts L0 at material/chapter/paragraph and keeps L4 at both axes", () => {
    expect(LOD_BANDS[0]).toEqual({ id: "L0", label: "素材 · 章 · 段", depth: 2 });
    expect(LOD_BANDS[4]).toEqual({ id: "L4", label: "词素 / 字母组合", depth: 6 });
    expect(mainZoomForLevel("morpheme")).toBe("L4");
    expect(mainZoomForLevel("letter_cluster")).toBe("L4");
  });
});

describe("world projection", () => {
  it("drops legacy summary nodes even when dirty data leaks in", () => {
    const nodes = [
      node({ uid: "m", level: "material" }),
      node({ uid: "ch", level: "chapter", parentUid: "m" }),
      node({ uid: "sum", level: "summary" as unknown as TreeNode["level"], parentUid: "m" }),
      node({ uid: "s", level: "sentence", parentUid: "ch" }),
    ];
    const world = buildWorld(nodes);
    expect([...world.byUid.keys()].sort()).toEqual(["ch", "m", "s"]);
    expect(world.nodes.every((item) => item.node.uid !== "sum")).toBe(true);
    expect(world.children.get("m")?.map((item) => item.uid)).toEqual(["ch"]);

    const visible = projectWorld(world, {
      zoomLevel: "L0",
      focusUid: null,
      expanded: new Set<string>(),
      currentUid: null,
    });
    expect(visible.map((item) => item.node.uid).sort()).toEqual(["ch", "m"]);
    expect(visible.every((item) => item.node.level !== ("summary" as string))).toBe(true);
  });

  it("keeps the focus path and current sentence visible beyond the base overview", () => {
    const nodes = [
      node({ uid: "m", level: "material" }),
      node({ uid: "ch", level: "chapter", parentUid: "m" }),
      node({ uid: "p", level: "paragraph", parentUid: "ch" }),
      node({ uid: "s1", level: "sentence", parentUid: "p" }),
      node({ uid: "s2", level: "sentence", parentUid: "p" }),
    ];
    const world = buildWorld(nodes);
    const visible = projectWorld(world, {
      zoomLevel: "L1",
      focusUid: "s1",
      expanded: new Set<string>(),
      currentUid: "s2",
    });
    expect(visible.map((item) => item.node.uid).sort()).toEqual(["ch", "m", "p", "s1", "s2"]);
  });

  it("never titles a node as a summary", () => {
    const legacy = node({ uid: "sum", level: "summary" as unknown as TreeNode["level"], text: "legacy" });
    expect(nodeTitle(legacy)).toBe("legacy");
  });
});

describe("formatClock", () => {
  it("floors milliseconds so caption and flow agree", () => {
    expect(formatClock(2_866)).toBe("0:02");
    expect(formatClock(4_200)).toBe("0:04");
    expect(formatClock(5_566)).toBe("0:05");
    expect(formatClock(734_200)).toBe("12:14");
    expect(formatClock(1_435_856)).toBe("23:55");
  });

  it("handles missing and negative values", () => {
    expect(formatClock(null)).toBe("–");
    expect(formatClock(undefined)).toBe("–");
    expect(formatClock(-1)).toBe("0:00");
  });
});
