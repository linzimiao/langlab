import type { TimedToken, TranscriptToken, TreeNode } from "./types";

type SentenceTiming = Pick<TreeNode, "startMs" | "endMs" | "text">;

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
      let interpolated = false;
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
