import type { Level, TreeNode, Viewport } from "./types";

export const LEVEL_RANK: Record<Level, number> = {
  material: 0,
  summary: 1,
  chapter: 1,
  paragraph: 2,
  sentence: 3,
  chunk: 4,
  word: 5,
  morpheme: 6,
  letter_cluster: 6,
};

export const LEVEL_LABEL: Record<Level, string> = {
  material: "素材",
  summary: "摘要",
  chapter: "章",
  paragraph: "段",
  sentence: "句",
  chunk: "语块",
  word: "词",
  morpheme: "词素",
  letter_cluster: "字母组合",
};

export const LOD_BANDS = [
  { id: "L0", label: "摘要 · 章 · 段", zoom: 0.4, depth: 2 },
  { id: "L1", label: "句", zoom: 0.8, depth: 3 },
  { id: "L2", label: "语块", zoom: 1.6, depth: 4 },
  { id: "L3", label: "词", zoom: 3.2, depth: 5 },
  { id: "L4", label: "字母组合", zoom: 6.0, depth: 6 },
] as const;

export const MIN_ZOOM = 0.2;
export const MAX_ZOOM = 8;

const X: Record<Level, number> = {
  material: 0,
  summary: 340,
  chapter: 340,
  paragraph: 720,
  sentence: 1100,
  chunk: 1780,
  word: 2260,
  morpheme: 2490,
  letter_cluster: 2490,
};

const WIDTH: Record<Level, number> = {
  material: 280,
  summary: 440,
  chapter: 300,
  paragraph: 300,
  sentence: 560,
  chunk: 380,
  word: 150,
  morpheme: 110,
  letter_cluster: 120,
};

const HEIGHT: Record<Level, number> = {
  material: 96,
  summary: 118,
  chapter: 74,
  paragraph: 70,
  sentence: 38,
  chunk: 34,
  word: 26,
  morpheme: 22,
  letter_cluster: 22,
};

const GAP: Record<Level, number> = {
  material: 24,
  summary: 22,
  chapter: 18,
  paragraph: 14,
  sentence: 9,
  chunk: 7,
  word: 4,
  morpheme: 4,
  letter_cluster: 4,
};

export const BRANCH_COLORS = ["#e2b15e", "#7fc9b7", "#8ab4f8", "#d8a0e0", "#a8c97f"];

export interface LayoutNode {
  node: TreeNode;
  x: number;
  y: number;
  w: number;
  h: number;
  rank: number;
  branch: number;
  preview: string;
  hasChildren: boolean;
  childCount: number;
  collapsed: boolean;
  lazy: boolean;
}

export interface Layout {
  nodes: LayoutNode[];
  edges: { from: LayoutNode; to: LayoutNode; branch: number }[];
  byUid: Map<string, LayoutNode>;
  bounds: { minX: number; minY: number; maxX: number; maxY: number; width: number; height: number };
  depth: number;
  visibleCount: number;
  totalCount: number;
  chapterIndex: Map<string, number>;
}

export function depthFromZoom(zoom: number): number {
  if (zoom < 0.55) return 2;
  if (zoom < 1.1) return 3;
  if (zoom < 2.2) return 4;
  if (zoom < 4.4) return 5;
  return 6;
}

export function bandFromZoom(zoom: number): (typeof LOD_BANDS)[number] {
  if (zoom < 0.55) return LOD_BANDS[0];
  if (zoom < 1.1) return LOD_BANDS[1];
  if (zoom < 2.2) return LOD_BANDS[2];
  if (zoom < 4.4) return LOD_BANDS[3];
  return LOD_BANDS[4];
}

function byOrdinal(a: TreeNode, b: TreeNode): number {
  return a.ordinal - b.ordinal || (a.startMs ?? 0) - (b.startMs ?? 0);
}

export function buildLayout(
  nodes: TreeNode[],
  collapsedUids: Set<string>,
  zoom: number,
): Layout {
  const depth = depthFromZoom(zoom);
  const byUid = new Map(nodes.map((node) => [node.uid, node]));
  const children = new Map<string, TreeNode[]>();
  for (const node of nodes) {
    if (!node.parentUid) continue;
    const list = children.get(node.parentUid) ?? [];
    list.push(node);
    children.set(node.parentUid, list);
  }
  for (const list of children.values()) list.sort(byOrdinal);

  const visible = new Set<string>();
  const collapsedVisible = new Set<string>();
  const previewCache = new Map<string, string>();

  const previewOf = (node: TreeNode): string => {
    const cached = previewCache.get(node.uid);
    if (cached !== undefined) return cached;
    if (node.text) return node.text;
    const queue = [...(children.get(node.uid) ?? [])];
    let found = "";
    while (queue.length && !found) {
      const next = queue.shift() as TreeNode;
      if (next.text) found = next.text;
      queue.push(...(children.get(next.uid) ?? []));
    }
    previewCache.set(node.uid, found);
    return found;
  };

  const walk = (node: TreeNode) => {
    const rank = LEVEL_RANK[node.level];
    if (rank > depth) return;
    visible.add(node.uid);
    const childList = children.get(node.uid) ?? [];
    const hasVisibleChild = childList.some((child) => LEVEL_RANK[child.level] <= depth);
    if (collapsedUids.has(node.uid) && hasVisibleChild) {
      collapsedVisible.add(node.uid);
      return;
    }
    for (const child of childList) walk(child);
  };
  const roots = nodes.filter((node) => !node.parentUid);
  roots.forEach(walk);

  const chapterIndex = new Map<string, number>();
  const assignBranch = (node: TreeNode, branch: number) => {
    let current: TreeNode | undefined = node;
    while (current) {
      if (current.level === "chapter") {
        const chapters = nodes.filter((item) => item.level === "chapter").sort(byOrdinal);
        const index = chapters.findIndex((item) => item.uid === current?.uid);
        branch = index >= 0 ? index % BRANCH_COLORS.length : branch;
        break;
      }
      const parentUid: string | null = current.parentUid;
      current = parentUid ? byUid.get(parentUid) : undefined;
    }
    chapterIndex.set(node.uid, branch);
  };

  const layouts = new Map<string, LayoutNode>();
  const order: LayoutNode[] = [];
  let cursor = 0;

  const place = (node: TreeNode, branch: number): LayoutNode => {
    assignBranch(node, branch);
    const ownBranch = chapterIndex.get(node.uid) ?? branch;
    const rank = LEVEL_RANK[node.level];
    const childList = (children.get(node.uid) ?? []).filter((child) => visible.has(child.uid));
    const loadedChildren = (children.get(node.uid) ?? []).length;
    const totalChildren = Math.max(loadedChildren, node.childCount ?? 0);
    const isCollapsed =
      (collapsedVisible.has(node.uid) && childList.length > 0) ||
      (childList.length === 0 && totalChildren > 0);
    const isLazy = childList.length === 0 && totalChildren > 0;
    let y: number;
    if (childList.length === 0 || isCollapsed) {
      y = cursor + HEIGHT[node.level] / 2;
      cursor += HEIGHT[node.level] + GAP[node.level];
    } else {
      const placedChildren = childList.map((child) => place(child, ownBranch));
      const first = placedChildren[0];
      const last = placedChildren[placedChildren.length - 1];
      y = (first.y + last.y) / 2;
      if (node.level === "chapter") cursor += 22;
    }
    const layout: LayoutNode = {
      node,
      x: X[node.level],
      y,
      w: WIDTH[node.level],
      h: HEIGHT[node.level],
      rank,
      branch: ownBranch,
      preview: previewOf(node),
      hasChildren: totalChildren > 0,
      childCount: totalChildren,
      collapsed: isCollapsed,
      lazy: isLazy,
    };
    layouts.set(node.uid, layout);
    order.push(layout);
    return layout;
  };

  roots.forEach((root) => place(root, 0));

  const edges: Layout["edges"] = [];
  for (const layout of order) {
    const parentUid: string | null = layout.node.parentUid;
    if (!parentUid) continue;
    const parent = layouts.get(parentUid);
    if (parent) edges.push({ from: parent, to: layout, branch: layout.branch });
  }

  const source = order.length ? order : [];
  const minX = source.length ? Math.min(...source.map((item) => item.x)) : 0;
  const maxX = source.length ? Math.max(...source.map((item) => item.x + item.w)) : 1000;
  const minY = source.length ? Math.min(...source.map((item) => item.y - item.h / 2)) : 0;
  const maxY = source.length ? Math.max(...source.map((item) => item.y + item.h / 2)) : 800;

  return {
    nodes: order,
    edges,
    byUid: layouts,
    bounds: { minX, minY, maxX, maxY, width: maxX - minX, height: maxY - minY },
    depth,
    visibleCount: order.length,
    totalCount: nodes.length,
    chapterIndex,
  };
}

export function screenToWorld(
  screenX: number,
  screenY: number,
  viewport: Viewport,
  width: number,
  height: number,
): { x: number; y: number } {
  return {
    x: viewport.cx + (screenX - width / 2) / viewport.zoom,
    y: viewport.cy + (screenY - height / 2) / viewport.zoom,
  };
}

export function worldToScreen(
  x: number,
  y: number,
  viewport: Viewport,
  width: number,
  height: number,
): { x: number; y: number } {
  return {
    x: (x - viewport.cx) * viewport.zoom + width / 2,
    y: (y - viewport.cy) * viewport.zoom + height / 2,
  };
}

export function fitViewport(
  bounds: Layout["bounds"],
  width: number,
  height: number,
  padding = 56,
  maxZoom = 1,
): Viewport {
  const usableW = Math.max(160, width - padding * 2);
  const usableH = Math.max(160, height - padding * 2);
  const zoom = Math.min(maxZoom, usableW / Math.max(bounds.width, 1), usableH / Math.max(bounds.height, 1));
  return {
    cx: bounds.minX + bounds.width / 2,
    cy: bounds.minY + bounds.height / 2,
    zoom: Math.max(MIN_ZOOM, zoom),
  };
}

export function ancestorsOf(uid: string, byUid: Map<string, LayoutNode>): Set<string> {
  const result = new Set<string>();
  let current = byUid.get(uid);
  while (current) {
    result.add(current.node.uid);
    const parentUid: string | null = current.node.parentUid;
    current = parentUid ? byUid.get(parentUid) : undefined;
  }
  return result;
}

export function formatTime(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "–";
  const total = Math.max(0, Math.round(ms / 1000));
  const minutes = Math.floor(total / 60);
  const seconds = total % 60;
  return `${minutes}:${String(seconds).padStart(2, "0")}`;
}

export function nodeTitle(node: TreeNode): string {
  if (node.level === "material") return node.label || node.text || "素材";
  if (node.level === "summary") return "素材摘要";
  if (node.level === "chapter" || node.level === "paragraph") return node.label || LEVEL_LABEL[node.level];
  return node.text || node.label || LEVEL_LABEL[node.level];
}

export function truncateByWidth(text: string | null | undefined, width: number, fontSize: number): string {
  if (!text) return "";
  let used = 0;
  let output = "";
  for (const char of Array.from(text)) {
    const cost = /[\u3000-\u9fff\uff00-\uffef]/.test(char) ? fontSize : fontSize * 0.56;
    if (used + cost > width) return `${output}…`;
    used += cost;
    output += char;
  }
  return output;
}

export function wrapByWidth(
  text: string | null | undefined,
  width: number,
  fontSize: number,
  maxLines: number,
): string[] {
  if (!text) return [];
  const lines: string[] = [];
  let current = "";
  let used = 0;
  for (const char of Array.from(text)) {
    const cost = /[\u3000-\u9fff\uff00-\uffef]/.test(char) ? fontSize : fontSize * 0.56;
    if (used + cost > width) {
      lines.push(current);
      if (lines.length === maxLines) {
        lines[maxLines - 1] = `${lines[maxLines - 1].slice(0, Math.max(0, lines[maxLines - 1].length - 1))}…`;
        return lines;
      }
      current = char;
      used = cost;
    } else {
      current += char;
      used += cost;
    }
  }
  if (current) lines.push(current);
  return lines;
}
