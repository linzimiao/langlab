import type { ReadingFoldGroup, ReadingLayer } from "../../core/types";

export const READING_LAYERS: readonly ReadingLayer[] = ["faithful", "clean", "written"];

export const READING_LAYER_LABELS: Record<ReadingLayer, string> = {
  faithful: "忠实层",
  clean: "清洗层",
  written: "书面改写层",
};

export const READING_LAYER_HINTS: Record<ReadingLayer, string> = {
  faithful: "保留填充词、自我修正、重复、缩略与连读弱读，token 时间戳可精准回听。",
  clean: "展开缩略与连读，隐藏填充词、修正与重复，词序保持原样。",
  written: "按词 / 块 / 句给出书面替代表达，保留核心含义；句级金标改写见对照视图。",
};

export const HIDE_FOLD_KINDS = new Set(["filler", "self_repair", "repetition"]);

export const TEXT_FOLD_KINDS = new Set([
  "filler",
  "self_repair",
  "repetition",
  "contraction",
  "linking",
  "weak_form",
]);

export interface FoldNode {
  group: ReadingFoldGroup;
  children: FoldNode[];
}

export function defaultCollapsedForLayer(
  groups: readonly ReadingFoldGroup[],
  layer: ReadingLayer,
): string[] {
  if (layer === "faithful") {
    return groups.filter((group) => group.default_collapsed).map((group) => group.id);
  }
  return groups
    .filter((group) => group.default_collapsed || HIDE_FOLD_KINDS.has(group.kind))
    .map((group) => group.id);
}

export function buildFoldTree(groups: readonly ReadingFoldGroup[]): FoldNode[] {
  const byId = new Map(groups.map((group) => [group.id, group]));
  const childMap = new Map<string, ReadingFoldGroup[]>();
  const roots: ReadingFoldGroup[] = [];
  for (const group of groups) {
    if (group.parent_group_id && byId.has(group.parent_group_id)) {
      const bucket = childMap.get(group.parent_group_id) ?? [];
      bucket.push(group);
      childMap.set(group.parent_group_id, bucket);
    } else {
      roots.push(group);
    }
  }
  const sortGroups = (items: ReadingFoldGroup[]) =>
    [...items].sort((left, right) => {
      if (left.start_ms !== right.start_ms) return left.start_ms - right.start_ms;
      if (left.end_ms !== right.end_ms) return right.end_ms - left.end_ms;
      return left.kind.localeCompare(right.kind);
    });
  const build = (group: ReadingFoldGroup): FoldNode => ({
    group,
    children: sortGroups(childMap.get(group.id) ?? []).map(build),
  });
  return sortGroups(roots).map(build);
}

export function groupsBySentence(groups: readonly ReadingFoldGroup[]): {
  sentenceId: string;
  ordinal: number;
  groups: ReadingFoldGroup[];
}[] {
  const grouped = new Map<string, { sentenceId: string; ordinal: number; groups: ReadingFoldGroup[] }>();
  for (const group of groups) {
    const current = grouped.get(group.sentence_id);
    if (current) {
      current.groups.push(group);
    } else {
      grouped.set(group.sentence_id, {
        sentenceId: group.sentence_id,
        ordinal: group.sentence_ordinal,
        groups: [group],
      });
    }
  }
  return Array.from(grouped.values())
    .sort((left, right) => left.ordinal - right.ordinal)
    .map((item) => ({
      ...item,
      groups: item.groups.sort((left, right) => left.start_ms - right.start_ms),
    }));
}

export function toggleId(ids: readonly string[], id: string): string[] {
  return ids.includes(id) ? ids.filter((item) => item !== id) : [...ids, id];
}
