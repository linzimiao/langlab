import type { SelectionState, TreeNode } from "./types";

export type TimingKind = "own" | "inherited" | "none";

export interface NodeTiming {
  kind: TimingKind;
  startMs: number | null;
  endMs: number | null;
  parentWordUid?: string;
}

type TimingNode = Pick<
  TreeNode,
  "level" | "timingSource" | "startMs" | "endMs" | "parentUid"
>;

const INHERITED_LEVELS = new Set(["morpheme", "letter_cluster"]);

export function nodeTiming(node: TimingNode): NodeTiming {
  if (INHERITED_LEVELS.has(node.level) || node.timingSource === "inherited") {
    return {
      kind: "inherited",
      startMs: node.startMs,
      endMs: node.endMs,
      parentWordUid: node.parentUid ?? undefined,
    };
  }
  if (
    node.startMs === null ||
    node.endMs === null ||
    node.endMs <= node.startMs
  ) {
    return { kind: "none", startMs: node.startMs, endMs: node.endMs };
  }
  return { kind: "own", startMs: node.startMs, endMs: node.endMs };
}

export function canSeek(timing: NodeTiming): boolean {
  return timing.kind === "own" || timing.kind === "inherited";
}

export function canLoop(timing: NodeTiming): boolean {
  return (
    timing.kind === "own" &&
    timing.startMs !== null &&
    timing.endMs !== null &&
    timing.endMs > timing.startMs
  );
}

export type LoopResolution =
  | { ok: true; uid: string; startMs: number; endMs: number }
  | { ok: false; reason: "empty" | "missing" | "inherited" | "timeless" };

/** Single source of truth for the R key and single-click loop creation. */
export function resolveSelectionLoop(
  selection: SelectionState | null,
  nodes: Map<string, TreeNode>,
): LoopResolution {
  if (!selection || selection.targetIds.length === 0) {
    return { ok: false, reason: "empty" };
  }
  const uid = selection.targetIds[0];
  const node = nodes.get(uid);
  if (!node) return { ok: false, reason: "missing" };
  const timing = nodeTiming(node);
  if (timing.kind === "inherited") return { ok: false, reason: "inherited" };
  if (!canLoop(timing)) return { ok: false, reason: "timeless" };
  return {
    ok: true,
    uid,
    startMs: timing.startMs as number,
    endMs: timing.endMs as number,
  };
}
