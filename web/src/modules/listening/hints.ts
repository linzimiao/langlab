import type { HintStatus } from "../../core/types";

export type ListeningHintAction =
  | "play_current"
  | "slow_listen"
  | "loop_sentence"
  | "open_pronunciation"
  | "retry_media"
  | "play_blind";

export type ListeningHintSignal = "first_visit" | "replay" | "low_score" | "stalled" | "error";

export interface ListeningHintSnapshot {
  ready: boolean;
  replayCount: number;
  replayText: string | null;
  quizAnswered: number;
  quizCorrect: number;
  stalled: boolean;
  error: string | null;
}

export interface ListeningHint {
  key: string;
  version: string;
  signal: ListeningHintSignal;
  title: string;
  body: string;
  actionLabel: string;
  action: ListeningHintAction;
  why: string;
  priority: number;
  cooldownSeconds: number;
}

export interface HintStateRecord {
  status: HintStatus;
  version: string;
  seen_count: number;
  cooldown_until: string | null;
  updated_at: string | null;
}

export type HintStateMap = Record<string, HintStateRecord>;

export interface HintLocalState {
  states: HintStateMap;
  firstSeenAt: string | null;
  closedAt: string | null;
  auto: boolean;
}

const VERSION = "v1";
const HOUR_SECONDS = 60 * 60;
const HOUR_MS = 60 * 60 * 1000;

export const PRACTICE_STEPS: ListeningHint[] = [
  {
    key: "practice_blind_listen",
    version: VERSION,
    signal: "first_visit",
    title: "1 · 先盲听一遍",
    body: "隐藏字幕，只记关键词和语气；不追求听懂每个词。",
    actionLabel: "隐藏字幕播放",
    action: "play_blind",
    why: "先建立整体意思，再处理局部发音，注意力不会被字幕占满。",
    priority: 0,
    cooldownSeconds: 0,
  },
  {
    key: "practice_slow_loop",
    version: VERSION,
    signal: "first_visit",
    title: "2 · 0.75× 逐句循环",
    body: "点句子或字幕中的词，定位后循环三遍，再回到常速。",
    actionLabel: "慢速循环当前句",
    action: "loop_sentence",
    why: "循环只重复一个意群，短时记忆压力更小，语音细节更容易被听见。",
    priority: 0,
    cooldownSeconds: 0,
  },
  {
    key: "practice_pronunciation",
    version: VERSION,
    signal: "first_visit",
    title: "3 · 对照口语与标准形式",
    body: "展开句子的「发音」，看 I'm ↔ I am、gonna ↔ going to 这类变化。",
    actionLabel: "展开当前句发音",
    action: "open_pronunciation",
    why: "先知道口语里哪里变了，再跟读，比逐词模仿更接近真实语流。",
    priority: 0,
    cooldownSeconds: 0,
  },
];

export function listeningHints(snapshot: ListeningHintSnapshot): ListeningHint[] {
  const hints: ListeningHint[] = [];

  if (snapshot.error) {
    hints.push({
      key: "media_error",
      version: VERSION,
      signal: "error",
      title: "媒体没能加载",
      body: snapshot.error,
      actionLabel: "切换音源重试",
      action: "retry_media",
      why: "媒体文件由本地 API 提供；视频缺失或编码不支持时，切换到音频通常可以继续。",
      priority: 100,
      cooldownSeconds: HOUR_SECONDS,
    });
  }

  if (snapshot.quizAnswered > 0 && snapshot.quizCorrect / snapshot.quizAnswered < 0.6) {
    hints.push({
      key: "low_quiz_score",
      version: VERSION,
      signal: "low_score",
      title: `预看小测 ${snapshot.quizCorrect}/${snapshot.quizAnswered}`,
      body: "正确率偏低时，先用 0.75× 逐句精听，再回到常速。",
      actionLabel: "0.75× 精听",
      action: "slow_listen",
      why: "预看只检查内容图式；小测没答对不代表听力失败，降低速度能先补上关键词。",
      priority: 90,
      cooldownSeconds: 12 * HOUR_SECONDS,
    });
  }

  if (snapshot.replayCount >= 3) {
    const label = snapshot.replayText ? `「${snapshot.replayText}」` : "同一处";
    hints.push({
      key: "replay_three_times",
      version: VERSION,
      signal: "replay",
      title: `${label} 已回听 ${snapshot.replayCount} 次`,
      body: "把句子拆成语块，逐个跟读，比整句反复硬听更有效。",
      actionLabel: "展开发音拆句",
      action: "open_pronunciation",
      why: "回听三次以上通常说明不是音量问题，而是连读、弱读或语块边界没听出来。",
      priority: 80,
      cooldownSeconds: 6 * HOUR_SECONDS,
    });
  }

  if (snapshot.stalled) {
    hints.push({
      key: "stalled_45s",
      version: VERSION,
      signal: "stalled",
      title: "停在这里一会儿了",
      body: "从当前句继续；如果没跟上，先降速再逐句。",
      actionLabel: "继续播放",
      action: "play_current",
      why: "暂停超过 45 秒且没有操作，通常是卡在某个词或句子上；先让声音继续更不容易放弃。",
      priority: 70,
      cooldownSeconds: HOUR_SECONDS,
    });
  }

  if (snapshot.ready) {
    hints.push({
      key: "first_visit",
      version: VERSION,
      signal: "first_visit",
      title: "第一次听这段材料？",
      body: "先盲听一遍抓主旨，再逐句精听；字幕和速度都可以随时调。",
      actionLabel: "播放当前句",
      action: "play_current",
      why: "先整体后局部，比一开始就逐词翻译更容易建立意思和语音的连接。",
      priority: 50,
      cooldownSeconds: 24 * HOUR_SECONDS,
    });
  }

  return hints.sort((left, right) => right.priority - left.priority);
}

function isResolved(record: HintStateRecord, hint: ListeningHint, now: number): boolean {
  if (record.version !== hint.version) return false;
  if (record.status === "dismissed") return true;
  if (record.seen_count >= 3) return true;
  if (record.cooldown_until && Date.parse(record.cooldown_until) > now) return true;
  if (record.status === "acted" && record.updated_at) {
    return Date.parse(record.updated_at) + 24 * HOUR_MS > now;
  }
  return false;
}

export function selectHints(
  snapshot: ListeningHintSnapshot,
  states: HintStateMap,
  firstVisit: boolean,
): ListeningHint[] {
  const now = Date.now();
  return listeningHints(snapshot)
    .filter((hint) => {
      if (hint.key === "first_visit" && !firstVisit) return false;
      const record = states[hint.key];
      return !record || !isResolved(record, hint, now);
    })
    .slice(0, 3);
}

export function hintStorageKey(moduleId: string, contentItemId: string): string {
  return `langlab.hints.${moduleId}.${contentItemId}`;
}

export function emptyHintLocal(): HintLocalState {
  return { states: {}, firstSeenAt: null, closedAt: null, auto: true };
}

export function readHintLocal(moduleId: string, contentItemId: string): HintLocalState {
  if (typeof window === "undefined") return emptyHintLocal();
  try {
    const raw = window.localStorage.getItem(hintStorageKey(moduleId, contentItemId));
    if (!raw) return emptyHintLocal();
    const parsed = JSON.parse(raw) as Partial<HintLocalState>;
    return {
      states: parsed.states && typeof parsed.states === "object" ? parsed.states : {},
      firstSeenAt: typeof parsed.firstSeenAt === "string" ? parsed.firstSeenAt : null,
      closedAt: typeof parsed.closedAt === "string" ? parsed.closedAt : null,
      auto: parsed.auto !== false,
    };
  } catch {
    return emptyHintLocal();
  }
}

export function writeHintLocal(
  moduleId: string,
  contentItemId: string,
  state: HintLocalState,
): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(hintStorageKey(moduleId, contentItemId), JSON.stringify(state));
  } catch {
    /* private mode and quota failures must not block hints */
  }
}
