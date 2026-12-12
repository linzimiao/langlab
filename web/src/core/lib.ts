import type { Cue, Level, SubtitleMode, WordAnchor } from "./types";

export const LEVELS: Level[] = ["word", "chunk", "sentence", "phenomenon"];

const LEVEL_LABELS: Record<Level, string> = {
  word: "词",
  chunk: "语块",
  sentence: "句子",
  phenomenon: "发音现象",
};

const PHENOMENON_LABELS: Record<string, string> = {
  contraction: "缩略",
  linking: "连读",
  weak_form: "弱读",
  elision: "省音",
  assimilation: "同化",
  flapping: "闪音",
  filler: "填充",
  self_repair: "自我修正",
  other: "其他",
};

export function levelLabel(level: Level): string {
  return LEVEL_LABELS[level];
}

export function phenomenonLabel(kind: string | null | undefined): string {
  if (!kind) return "现象";
  return PHENOMENON_LABELS[kind] ?? kind;
}

export function formatTime(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds < 0) return "0:00";
  const whole = Math.floor(seconds);
  const minutes = Math.floor(whole / 60);
  const rest = whole % 60;
  return `${minutes}:${rest.toString().padStart(2, "0")}`;
}

export function formatDuration(seconds: number): string {
  return formatTime(Math.round(seconds));
}

export function formatTimePrecise(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds < 0) return "0:00.0";
  const whole = Math.floor(seconds);
  const tenths = Math.floor((seconds - whole) * 10);
  const minutes = Math.floor(whole / 60);
  const rest = whole % 60;
  return `${minutes}:${rest.toString().padStart(2, "0")}.${tenths}`;
}

export function formatRate(rate: number): string {
  return `${Number.isInteger(rate) ? rate.toFixed(0) : rate.toFixed(2).replace(/0$/, "")}x`;
}

export function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

export function activeCueIndex(cues: Cue[], time: number): number {
  if (cues.length === 0) return -1;
  let low = 0;
  let high = cues.length - 1;
  let result = 0;
  while (low <= high) {
    const mid = Math.floor((low + high) / 2);
    if (cues[mid].start <= time + 0.001) {
      result = mid;
      low = mid + 1;
    } else {
      high = mid - 1;
    }
  }
  return result;
}

export function activeWord(cue: Cue | null, time: number): WordAnchor | null {
  if (!cue) return null;
  for (const word of cue.words) {
    if (word.start <= time + 0.001 && time < word.end + 0.001) return word;
  }
  return null;
}

export interface SubtitleLines {
  primary: string;
  secondary: string | null;
}

export function subtitleLines(cue: Cue | null, mode: SubtitleMode): SubtitleLines | null {
  if (!cue || mode === "off") return null;
  if (mode === "standard") return { primary: cue.text, secondary: null };
  if (mode === "spoken") return { primary: cue.spoken_text || cue.text, secondary: null };
  const secondary =
    cue.translation && cue.translation !== cue.text
      ? cue.translation
      : cue.spoken_text && cue.spoken_text !== cue.text
        ? cue.spoken_text
        : null;
  return { primary: cue.text, secondary };
}

export function subtitleModeLabel(mode: SubtitleMode): string {
  return { standard: "标准", spoken: "口语", dual: "双语", off: "关闭" }[mode];
}

export function uuid(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  const bytes = new Uint8Array(16);
  if (typeof crypto !== "undefined" && typeof crypto.getRandomValues === "function") {
    crypto.getRandomValues(bytes);
  } else {
    for (let i = 0; i < bytes.length; i += 1) bytes[i] = Math.floor(Math.random() * 256);
  }
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

export function uid(): string {
  return uuid();
}

export function percent(value: number, total: number): number {
  if (!total) return 0;
  return clamp((value / total) * 100, 0, 100);
}

export function uniqueSpeakers(cues: Cue[]): string[] {
  return Array.from(new Set(cues.map((cue) => cue.speaker)));
}
