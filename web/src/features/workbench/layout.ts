import type { Level, TreeNode, Viewport, ZoomLevel } from "./types";

export const STRUCTURAL_LEVELS: Level[] = [
  "material",
  "chapter",
  "paragraph",
  "sentence",
  "chunk",
  "word",
  "morpheme",
  "letter_cluster",
];

export function isStructuralLevel(value: string): value is Level {
  return (STRUCTURAL_LEVELS as string[]).includes(value);
}

export const LEVEL_RANK: Record<Level, number> = {
  material: 0,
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
  chapter: "章",
  paragraph: "段",
  sentence: "句",
  chunk: "语块",
  word: "词",
  morpheme: "词素",
  letter_cluster: "字母组合",
};

export const LOD_BANDS: { id: ZoomLevel; label: string; depth: number }[] = [
  { id: "L0", label: "素材 · 章 · 段", depth: 2 },
  { id: "L1", label: "句", depth: 3 },
  { id: "L2", label: "语块", depth: 4 },
  { id: "L3", label: "词", depth: 5 },
  { id: "L4", label: "词素 / 字母组合", depth: 6 },
];

export const ZOOM_LEVELS: ZoomLevel[] = ["L0", "L1", "L2", "L3", "L4"];
export const MIN_ZOOM = 0.18;
export const MAX_ZOOM = 4;
const MAX_ROWS = 720;

const X: Record<Level, number> = {
  material: 0,
  chapter: 340,
  paragraph: 720,
  sentence: 1100,
  chunk: 1780,
  word: 2260,
  morpheme: 2520,
  letter_cluster: 2520,
};

const WIDTH: Record<Level, number> = {
  material: 280,
  chapter: 300,
  paragraph: 300,
  sentence: 560,
  chunk: 380,
  word: 200,
  morpheme: 148,
  letter_cluster: 148,
};

const HEIGHT: Record<Level, number> = {
  material: 92,
  chapter: 68,
  paragraph: 62,
  sentence: 74,
  chunk: 54,
  word: 48,
  morpheme: 56,
  letter_cluster: 56,
};

export interface LayoutNode {
  node: TreeNode;
  x: number;
  y: number;
  w: number;
  h: number;
  rank: number;
  branch: number;
  chapterUid: string | null;
  childCount: number;
}

export interface WorldLayout {
  nodes: LayoutNode[];
  byUid: Map<string, LayoutNode>;
  children: Map<string, TreeNode[]>;
  bounds: { minX: number; minY: number; maxX: number; maxY: number; width: number; height: number };
}

function byOrdinal(a: TreeNode, b: TreeNode): number {
  return a.ordinal - b.ordinal || (a.startMs ?? 0) - (b.startMs ?? 0);
}

function chapterOf(node: TreeNode, byUid: Map<string, TreeNode>): string | null {
  let current: TreeNode | undefined = node;
  while (current) {
    if (current.level === "chapter") return current.uid;
    current = current.parentUid ? byUid.get(current.parentUid) : undefined;
  }
  return null;
}

/**
 * Place every node once, at maximum depth, so world coordinates never reflow
 * when zoom, focus or expansion changes. Parent Y is centered over all of its
 * children; rows are clamped to a finite canvas (`MAX_ROWS`).
 */
export function buildWorld(allNodes: TreeNode[]): WorldLayout {
  const nodes = allNodes.filter((node) => isStructuralLevel(node.level));
  const byNode = new Map(nodes.map((node) => [node.uid, node]));
  const children = new Map<string, TreeNode[]>();
  for (const node of nodes) {
    if (!node.parentUid) continue;
    const list = children.get(node.parentUid) ?? [];
    list.push(node);
    children.set(node.parentUid, list);
  }
  for (const list of children.values()) list.sort(byOrdinal);

  const layouts = new Map<string, LayoutNode>();
  const order: LayoutNode[] = [];
  const rowHeight = 62;
  let cursor = 0;

  const chapterIndex = new Map<string, number>();
  nodes
    .filter((node) => node.level === "chapter")
    .sort(byOrdinal)
    .forEach((node, index) => chapterIndex.set(node.uid, index % 2));

  const place = (node: TreeNode): LayoutNode => {
    const childList = children.get(node.uid) ?? [];
    const placedChildren = childList.map((child) => place(child));
    const h = HEIGHT[node.level] ?? 44;
    let y: number;
    if (placedChildren.length === 0) {
      y = Math.min(cursor, MAX_ROWS) * rowHeight + rowHeight / 2;
      cursor += 1;
    } else {
      y = (placedChildren[0].y + placedChildren[placedChildren.length - 1].y) / 2;
    }
    const chapterUid = chapterOf(node, byNode);
    const layout: LayoutNode = {
      node,
      x: X[node.level] ?? 0,
      y,
      w: WIDTH[node.level] ?? 180,
      h,
      rank: LEVEL_RANK[node.level],
      branch: chapterUid ? (chapterIndex.get(chapterUid) ?? 0) : 0,
      chapterUid,
      childCount: Math.max(childList.length, node.childCount ?? 0),
    };
    layouts.set(node.uid, layout);
    order.push(layout);
    return layout;
  };

  nodes
    .filter((node) => !node.parentUid)
    .sort(byOrdinal)
    .forEach((root) => place(root));

  const minX = order.length ? Math.min(...order.map((item) => item.x)) : 0;
  const maxX = order.length ? Math.max(...order.map((item) => item.x + item.w)) : 1000;
  const minY = order.length ? Math.min(...order.map((item) => item.y - item.h / 2)) : 0;
  const maxY = order.length ? Math.max(...order.map((item) => item.y + item.h / 2)) : 800;

  return {
    nodes: order,
    byUid: layouts,
    children,
    bounds: { minX, minY, maxX, maxY, width: maxX - minX, height: maxY - minY },
  };
}

export interface ProjectionOptions {
  zoomLevel: ZoomLevel;
  focusUid: string | null;
  expanded: Set<string>;
  currentUid?: string | null;
}

/**
 * Visible set = base overview (chapter/paragraph) + the focus path (ancestors,
 * focus, direct children at the current LOD) + the current playback sentence
 * path + explicit expansions. Zoom never reveals sibling subtrees in bulk.
 */
export function projectWorld(world: WorldLayout, options: ProjectionOptions): LayoutNode[] {
  const depth = LOD_BANDS.find((band) => band.id === options.zoomLevel)?.depth ?? 2;
  const visible = new Set<string>();
  const focus = options.focusUid ? world.byUid.get(options.focusUid) : undefined;

  for (const layout of world.nodes) {
    if (layout.rank <= Math.min(2, depth)) visible.add(layout.node.uid);
  }

  let cursor = focus;
  const ancestors: LayoutNode[] = [];
  while (cursor) {
    ancestors.push(cursor);
    cursor = cursor.node.parentUid ? world.byUid.get(cursor.node.parentUid) : undefined;
  }
  for (const layout of ancestors) visible.add(layout.node.uid);

  // The stage projection's current sentence must exist in the canvas even when
  // playback has moved outside the focused chapter and follow is disabled.
  let current = options.currentUid ? world.byUid.get(options.currentUid) : undefined;
  while (current) {
    visible.add(current.node.uid);
    current = current.node.parentUid ? world.byUid.get(current.node.parentUid) : undefined;
  }

  if (focus) {
    visible.add(focus.node.uid);
    if (focus.rank < depth) {
      for (const child of world.children.get(focus.node.uid) ?? []) visible.add(child.uid);
    }
    if (depth >= 5) {
      for (const child of world.children.get(focus.node.uid) ?? []) {
        if (child.level === "chunk" || child.level === "word") {
          visible.add(child.uid);
          if (depth >= 6) {
            for (const grandchild of world.children.get(child.uid) ?? []) visible.add(grandchild.uid);
          }
        }
      }
    }
  }

  const expand = (uid: string, level: number) => {
    if (level > 4) return;
    for (const child of world.children.get(uid) ?? []) {
      visible.add(child.uid);
      if (options.expanded.has(child.uid)) expand(child.uid, level + 1);
    }
  };
  for (const uid of options.expanded) expand(uid, 0);

  return world.nodes.filter((layout) => visible.has(layout.node.uid));
}

export function boundsOf(layouts: LayoutNode[]) {
  if (!layouts.length) return { minX: 0, minY: 0, maxX: 1000, maxY: 800, width: 1000, height: 800 };
  const minX = Math.min(...layouts.map((item) => item.x));
  const maxX = Math.max(...layouts.map((item) => item.x + item.w));
  const minY = Math.min(...layouts.map((item) => item.y - item.h / 2));
  const maxY = Math.max(...layouts.map((item) => item.y + item.h / 2));
  return { minX, minY, maxX, maxY, width: maxX - minX, height: maxY - minY };
}

export function fitViewport(
  bounds: { minX: number; minY: number; maxX: number; maxY: number; width: number; height: number },
  width: number,
  height: number,
  padding = 56,
  maxZoom = 1.2,
): Viewport {
  const usableW = Math.max(1, width - padding * 2);
  const usableH = Math.max(1, height - padding * 2);
  const zoom = Math.min(maxZoom, usableW / Math.max(bounds.width, 1), usableH / Math.max(bounds.height, 1));
  return {
    cx: bounds.minX + bounds.width / 2,
    cy: bounds.minY + bounds.height / 2,
    zoom: Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, zoom)),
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

export function formatClock(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "–";
  const total = Math.max(0, Math.floor(ms / 1000));
  const minutes = Math.floor(total / 60);
  const seconds = total % 60;
  return `${minutes}:${String(seconds).padStart(2, "0")}`;
}

export function nodeTitle(node: TreeNode): string {
  if (node.level === "material") return node.label || node.text || "素材";
  if (node.level === "chapter" || node.level === "paragraph") return node.label || LEVEL_LABEL[node.level];
  return node.text || node.label || LEVEL_LABEL[node.level];
}

export function mainZoomForLevel(level: Level): ZoomLevel {
  if (level === "material" || level === "chapter") return "L0";
  if (level === "paragraph") return "L1";
  if (level === "sentence") return "L2";
  if (level === "chunk") return "L3";
  return "L4";
}
