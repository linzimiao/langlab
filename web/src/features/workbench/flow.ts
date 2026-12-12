import type { TreeNode } from "./types";

export const FLOW_PX_PER_MS = 0.06;
export const FLOW_READING_RATIO = 0.6;
export const FLOW_MAX_BLOCKS = 80;

export function readingLinePx(height: number): number {
  return height * FLOW_READING_RATIO;
}

export function flowTopAt(startMs: number, playheadMs: number, height: number): number {
  return readingLinePx(height) + (startMs - playheadMs) * FLOW_PX_PER_MS;
}

export function flowScrollTop(playheadMs: number): number {
  return Math.max(0, playheadMs * FLOW_PX_PER_MS);
}

export function flowPinOffset(startMs: number, playheadMs: number): number {
  return (playheadMs - startMs) * FLOW_PX_PER_MS;
}

export function localStructureShift(
  localBottom: number,
  nextTops: number[],
  gap = 8,
): number {
  if (nextTops.length === 0) return 0;
  return Math.max(0, localBottom + gap - Math.min(...nextTops));
}

export interface FlowWindow {
  start: number;
  end: number;
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

/**
 * Keep at most `max` sentence blocks in the DOM. The window follows the
 * playing sentence while following, or the scroll anchor while manual.
 */
export function virtualWindow(
  total: number,
  activeIndex: number | null,
  manualIndex: number | null,
  selectedIndex: number | null = null,
  max = FLOW_MAX_BLOCKS,
): FlowWindow {
  if (total <= 0) return { start: 0, end: 0 };
  const size = Math.min(max, total);
  if (size === total) return { start: 0, end: total };
  const center = manualIndex ?? activeIndex ?? 0;
  let start = clamp(center - Math.floor(size / 2), 0, total - size);
  if (selectedIndex !== null) {
    if (selectedIndex < start) start = selectedIndex;
    else if (selectedIndex >= start + size) start = selectedIndex - size + 1;
    start = clamp(start, 0, total - size);
  }
  return { start, end: start + size };
}

export interface LocalStructure {
  chunks: TreeNode[];
  currentChunkUid: string | null;
  words: TreeNode[];
  currentWordUid: string | null;
}

function timeOf(node: TreeNode): number {
  return Number.isFinite(node.startMs) ? Number(node.startMs) : Number.MAX_SAFE_INTEGER;
}

function endOf(node: TreeNode): number {
  return Number.isFinite(node.endMs) ? Number(node.endMs) : timeOf(node) + 1;
}

/**
 * The paused local structure only expands the current sentence: its chunks,
 * then the words of the current chunk. Neighbouring sentences stay one line.
 */
export function buildLocalStructure(
  childrenByParent: Map<string, TreeNode[]>,
  sentenceUid: string | null,
  playheadMs: number,
): LocalStructure {
  if (!sentenceUid) return { chunks: [], currentChunkUid: null, words: [], currentWordUid: null };
  const chunks = [...(childrenByParent.get(sentenceUid) ?? [])]
    .filter((node) => node.level === "chunk")
    .sort((a, b) => a.ordinal - b.ordinal || timeOf(a) - timeOf(b));
  let currentChunk: TreeNode | null = null;
  for (const chunk of chunks) {
    if (timeOf(chunk) <= playheadMs) currentChunk = chunk;
    else break;
  }
  if (!currentChunk && chunks.length > 0) currentChunk = chunks[0];
  const words = currentChunk
    ? [...(childrenByParent.get(currentChunk.uid) ?? [])]
        .filter((node) => node.level === "word")
        .sort((a, b) => a.ordinal - b.ordinal || timeOf(a) - timeOf(b))
    : [];
  let currentWord: TreeNode | null = null;
  for (const word of words) {
    if (timeOf(word) <= playheadMs && playheadMs < endOf(word)) currentWord = word;
    else if (timeOf(word) > playheadMs) break;
  }
  return {
    chunks,
    currentChunkUid: currentChunk?.uid ?? null,
    words,
    currentWordUid: currentWord?.uid ?? null,
  };
}
