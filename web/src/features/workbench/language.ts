import type { TranscriptSentence } from "./types";

export type TranslationSentence = Pick<TranscriptSentence, "translationZh"> & {
  translation_zh?: string | null;
};

export function translatedSentenceText(sentence: TranslationSentence): string | null {
  const raw = sentence.translationZh ?? sentence.translation_zh ?? "";
  const text = String(raw).replace(/\s+/g, " ").trim();
  return text.length > 0 ? text : null;
}

export function visibleTranslation(
  showTranslation: boolean,
  sentence: TranslationSentence,
): string | null {
  if (!showTranslation) return null;
  return translatedSentenceText(sentence);
}

export function translationFlag(value: unknown): boolean {
  return value === true;
}

export function toggleTranslation(current: boolean): boolean {
  return !current;
}
