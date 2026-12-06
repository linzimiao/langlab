import type { ReadingComparisonSentence, ReadingFoldGroup, Level } from "./types";
import type { LoopRange, useMediaPlayer } from "./useMediaPlayer";
import type { FoldGroup, RenderToken } from "../packages/subtitles";
export type PlayerController = ReturnType<typeof useMediaPlayer>;

export interface SeekOptions {
  loop?: boolean;
  play?: boolean;
}

export function rangeFromToken(token: RenderToken): LoopRange {
  return {
    unitId: token.id,
    label: token.text,
    level: "word",
    start: token.start_ms / 1000,
    end: Math.max(token.end_ms / 1000, token.start_ms / 1000 + 0.05),
  };
}

export function rangeFromFold(
  group: FoldGroup,
  tokens: readonly RenderToken[],
): LoopRange | null {
  const members = tokens.filter((token) => group.member_token_ids.includes(token.id));
  if (members.length === 0) return null;
  return {
    unitId: group.id,
    label: group.label,
    level: "chunk",
    start: Math.min(...members.map((token) => token.start_ms)) / 1000,
    end: Math.max(...members.map((token) => token.end_ms)) / 1000,
  };
}

export function rangeFromReadingFold(group: ReadingFoldGroup): LoopRange {
  const level: Level = group.level === "sentence" ? "sentence" : group.level === "chunk" ? "chunk" : "word";
  return {
    unitId: group.id,
    label: group.label,
    level,
    start: group.start_ms / 1000,
    end: Math.max(group.end_ms / 1000, group.start_ms / 1000 + 0.05),
  };
}

export function rangeFromComparison(sentence: ReadingComparisonSentence): LoopRange {
  return {
    unitId: sentence.sentence_id,
    label: sentence.faithful_text,
    level: "sentence",
    start: sentence.start_ms / 1000,
    end: Math.max(sentence.end_ms / 1000, sentence.start_ms / 1000 + 0.05),
  };
}

/**
 * The single seek rule for time-anchored text: move to the range, optionally
 * arm A-B loop, and play. The loop checkbox is the user's configuration; when
 * it is off the jump is a plain seek and any previous loop is cleared.
 */
export function activateSeek(
  player: PlayerController,
  range: LoopRange,
  options: SeekOptions = {},
): void {
  const loop = options.loop ?? player.loopEnabled;
  const play = options.play ?? true;
  if (loop) player.armLoop(range);
  else player.clearLoop();
  player.seek(range.start, { play });
}

/**
 * Transport nudges keep an armed loop only while the destination stays inside
 * it; jumping beyond the A-B window clears the loop so the playhead can move.
 */
export function nudgeSeek(player: PlayerController, delta: number): void {
  const target = player.time + delta;
  const loop = player.loop;
  const keep =
    loop && player.loopEnabled && target >= loop.start && target <= loop.end ? loop : null;
  player.seekBy(delta, { loop: keep });
}
