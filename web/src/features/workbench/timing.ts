import type { TimedToken, TranscriptToken, TreeNode } from "./types";

type SentenceTiming = Pick<TreeNode, "startMs" | "endMs" | "text">;

export const SENTENCE_TAIL_MS = 120;

export type SentenceStatus = "active" | "tail" | "upcoming" | "gap";

export interface ActiveSentence<T> {
  sentence: T | null;
  status: SentenceStatus;
}

function startOf(sentence: { startMs: number | null }): number | null {
  return Number.isFinite(sentence.startMs) ? Number(sentence.startMs) : null;
}

function endOf(sentence: { endMs: number | null }): number | null {
  return Number.isFinite(sentence.endMs) ? Number(sentence.endMs) : null;
}

/**
 * Resolve the sentence that owns `t` using half-open ranges. A finished
 * sentence stays for at most SENTENCE_TAIL_MS before the UI shows a gap.
 */
export function activeSentence<T extends { startMs: number | null; endMs: number | null }>(
  ordered: T[],
  t: number,
  tailMs = SENTENCE_TAIL_MS,
): ActiveSentence<T> {
  if (ordered.length === 0) return { sentence: null, status: "gap" };
  const firstStart = startOf(ordered[0]);
  if (firstStart !== null && t < firstStart) {
    return { sentence: ordered[0], status: "upcoming" };
  }
  let candidate: T | null = null;
  for (const sentence of ordered) {
    const start = startOf(sentence);
    if (start !== null && start <= t) candidate = sentence;
    else if (start !== null && start > t) break;
  }
  if (!candidate) return { sentence: ordered[0], status: "upcoming" };
  const start = startOf(candidate);
  const end = endOf(candidate);
  if (start !== null && end !== null && start <= t && t < end) {
    return { sentence: candidate, status: "active" };
  }
  if (end !== null && end <= t && t - end <= tailMs) {
    return { sentence: candidate, status: "tail" };
  }
  return { sentence: null, status: "gap" };
}

export function activeToken<T extends { fromMs: number; toMs: number }>(
  ordered: T[],
  t: number,
): T | null {
  let candidate: T | null = null;
  for (const token of ordered) {
    if (token.fromMs <= t && t < token.toMs) candidate = token;
    else if (token.fromMs > t) break;
  }
  return candidate;
}

export function buildTimedTokens(
  tokens: TranscriptToken[],
  sentences: Map<string, SentenceTiming>,
): TimedToken[] {
  const groups = new Map<string, TranscriptToken[]>();
  for (const token of tokens) {
    const list = groups.get(token.sentenceUid) ?? [];
    list.push(token);
    groups.set(token.sentenceUid, list);
  }
  const result: TimedToken[] = [];
  for (const [sentenceUid, list] of groups) {
    const sentence = sentences.get(sentenceUid);
    const sentenceStart = sentence?.startMs ?? null;
    const sentenceEnd = sentence?.endMs ?? null;
    const totalChars =
      sentence?.text?.length ?? Math.max(1, ...list.map((token) => token.charEnd ?? 0));
    list.sort((a, b) => (a.charStart ?? 0) - (b.charStart ?? 0));
    list.forEach((token, index) => {
      let from = token.startMs;
      let to = token.endMs;
      let interpolated =
        token.interpolated === true || token.timingSource === "seed_interpolated";
      if (from === null || to === null || to <= from) {
        if (sentenceStart !== null && sentenceEnd !== null) {
          const charStart = token.charStart ?? Math.round((totalChars * index) / list.length);
          const charEnd = token.charEnd ?? Math.round((totalChars * (index + 1)) / list.length);
          const ratioStart = Math.max(0, Math.min(1, charStart / totalChars));
          const ratioEnd = Math.max(ratioStart, Math.min(1, charEnd / totalChars));
          from = sentenceStart + (sentenceEnd - sentenceStart) * ratioStart;
          to = sentenceStart + (sentenceEnd - sentenceStart) * ratioEnd;
          interpolated = true;
        } else {
          from = 0;
          to = 0;
        }
      }
      result.push({
        ...token,
        fromMs: Math.max(0, Math.round(from ?? 0)),
        toMs: Math.max(from ?? 0, Math.round(to ?? 0)),
        interpolated,
      });
    });
  }
  return result.sort((a, b) => a.fromMs - b.fromMs);
}
