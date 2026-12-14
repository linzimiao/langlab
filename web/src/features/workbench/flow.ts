import type { TreeNode } from "./types";

export const FLOW_READING_RATIO = 0.6;
export const FLOW_RADIUS_DESKTOP = 12;
export const FLOW_RADIUS_MOBILE = 8;
export const FLOW_PAUSE_THRESHOLD_MS = 10_000;

export function readingLinePx(height: number): number {
  return height * FLOW_READING_RATIO;
}

export interface FlowWindow {
  start: number;
  end: number;
}

/**
 * The flow only keeps the current sentence and its neighbours in the DOM.
 * Reading position is document flow, not absolute time.
 */
export function flowWindow(
  total: number,
  centerIndex: number | null,
  radius: number,
): FlowWindow {
  if (total <= 0) return { start: 0, end: 0 };
  const center = Math.min(total - 1, Math.max(0, centerIndex ?? 0));
  return {
    start: Math.max(0, center - radius),
    end: Math.min(total, center + radius + 1),
  };
}

export function flowScrollTarget(
  blockTop: number,
  blockHeight: number,
  viewportHeight: number,
): number {
  return Math.max(0, blockTop + blockHeight / 2 - readingLinePx(viewportHeight));
}

export function localGroupScrollTarget(
  groupTop: number,
  groupHeight: number,
  viewportHeight: number,
): number {
  return Math.max(0, groupTop + groupHeight / 2 - readingLinePx(viewportHeight));
}

export function clampScrollTop(
  value: number,
  scrollHeight: number,
  clientHeight: number,
): number {
  return Math.max(0, Math.min(value, Math.max(0, scrollHeight - clientHeight)));
}

export function pauseGapMs(
  previousEndMs: number,
  nextStartMs: number,
  thresholdMs = FLOW_PAUSE_THRESHOLD_MS,
): number {
  if (!Number.isFinite(previousEndMs) || !Number.isFinite(nextStartMs)) return 0;
  const gap = nextStartMs - previousEndMs;
  return gap >= thresholdMs ? gap : 0;
}

export interface LocalStructure {
  chunks: TreeNode[];
  currentChunkUid: string | null;
  aboveChunks: TreeNode[];
  belowChunks: TreeNode[];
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
 * The paused local structure expands around the current chunk: previous
 * chunks sit above the sentence, the current and later chunks plus the
 * current chunk's words sit below it.
 */
export function buildLocalStructure(
  childrenByParent: Map<string, TreeNode[]>,
  sentenceUid: string | null,
  playheadMs: number,
): LocalStructure {
  if (!sentenceUid) {
    return {
      chunks: [],
      currentChunkUid: null,
      aboveChunks: [],
      belowChunks: [],
      words: [],
      currentWordUid: null,
    };
  }
  const chunks = [...(childrenByParent.get(sentenceUid) ?? [])]
    .filter((node) => node.level === "chunk")
    .sort((a, b) => a.ordinal - b.ordinal || timeOf(a) - timeOf(b));
  let currentChunk: TreeNode | null = null;
  for (const chunk of chunks) {
    if (timeOf(chunk) <= playheadMs) currentChunk = chunk;
    else break;
  }
  if (!currentChunk && chunks.length > 0) currentChunk = chunks[0];
  const currentChunkIndex = currentChunk
    ? chunks.findIndex((chunk) => chunk.uid === currentChunk?.uid)
    : -1;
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
    aboveChunks: currentChunkIndex > 0 ? chunks.slice(0, currentChunkIndex) : [],
    belowChunks: currentChunkIndex >= 0 ? chunks.slice(currentChunkIndex) : chunks,
    words,
    currentWordUid: currentWord?.uid ?? null,
  };
}
