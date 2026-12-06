import type {
  FoldGroup,
  LayerId,
  LayerState,
  RenderDocument,
  RenderMode,
  RenderToken,
  RenderVariant,
} from "./types";
import { LAYER_IDS } from "./types";

export interface RenderSentence {
  id: string;
  speaker: string;
  tokens: RenderToken[];
}

export type RenderEntry =
  | {
      kind: "token";
      token: RenderToken;
      group: FoldGroup | null;
      text: string;
      secondary: string | null;
      folded: boolean;
    }
  | { kind: "fold"; group: FoldGroup; count: number };

export interface VisibilityOptions {
  mode?: RenderMode;
  variant?: RenderVariant;
  sentenceId?: string | null;
  collapsedGroups?: readonly string[];
}

export function validateRenderDocument(value: unknown): string[] {
  const issues: string[] = [];
  if (!value || typeof value !== "object") return ["document must be an object"];
  const doc = value as Partial<RenderDocument>;
  if (doc.contract_version !== "1.0.0") issues.push("contract_version must be 1.0.0");
  if (!doc.document_id) issues.push("document_id is required");
  if (!["listening", "reading", "speaking"].includes(String(doc.source_module))) {
    issues.push("source_module is invalid");
  }
  if (!doc.source_id) issues.push("source_id is required");
  if (!["faithful", "clean", "dual", "rewritten"].includes(String(doc.mode))) {
    issues.push("mode is invalid");
  }
  if (!Array.isArray(doc.layers) || doc.layers.length !== LAYER_IDS.length) {
    issues.push("layers must contain all seven visual layers");
  }
  if (!Array.isArray(doc.tokens)) {
    issues.push("tokens must be an array");
    return issues;
  }
  const tokenIds = new Set<string>();
  for (const token of doc.tokens) {
    if (!token.id || tokenIds.has(token.id)) issues.push(`duplicate or empty token id: ${token.id}`);
    tokenIds.add(token.id);
    if (!token.sentence_id) issues.push(`token ${token.id} missing sentence_id`);
    if (!token.anchor || token.anchor.segment_id !== doc.source_id) {
      issues.push(`token ${token.id} anchor does not match source_id`);
    }
    if (!Number.isFinite(token.start_ms) || !Number.isFinite(token.end_ms) || token.end_ms < token.start_ms) {
      issues.push(`token ${token.id} has invalid timing`);
    }
  }
  for (const group of doc.fold_groups ?? []) {
    for (const member of group.member_token_ids) {
      if (!tokenIds.has(member)) issues.push(`fold group ${group.id} references unknown token ${member}`);
    }
  }
  return issues;
}

export function documentSentences(document: RenderDocument): RenderSentence[] {
  const sentences = new Map<string, RenderSentence>();
  for (const token of document.tokens) {
    const current = sentences.get(token.sentence_id);
    if (current) current.tokens.push(token);
    else sentences.set(token.sentence_id, { id: token.sentence_id, speaker: token.speaker, tokens: [token] });
  }
  return Array.from(sentences.values());
}

export function defaultLayerState(document: RenderDocument): LayerState {
  const state = Object.fromEntries(LAYER_IDS.map((id) => [id, true])) as LayerState;
  for (const layer of document.layers) state[layer.id] = layer.enabled;
  return state;
}

export function toggleLayer(state: LayerState, id: LayerId): LayerState {
  return { ...state, [id]: !state[id] };
}

export function defaultCollapsedGroups(document: RenderDocument): string[] {
  return document.fold_groups.filter((group) => group.default_collapsed).map((group) => group.id);
}

export function foldGroupIndex(document: RenderDocument): Map<string, FoldGroup> {
  return new Map(document.fold_groups.map((group) => [group.id, group]));
}

export function foldGroupsForTokens(
  document: RenderDocument,
  collapsedGroups: readonly string[],
): Map<string, FoldGroup> {
  const collapsed = new Set(collapsedGroups);
  const byToken = new Map<string, FoldGroup>();
  for (const group of document.fold_groups) {
    if (!collapsed.has(group.id)) continue;
    for (const member of group.member_token_ids) byToken.set(member, group);
  }
  return byToken;
}

export function tokenDisplayText(token: RenderToken, mode: RenderMode, variant: RenderVariant): string {
  if (variant === "spoken") return token.spoken_text !== null && token.spoken_text !== undefined ? token.spoken_text : token.text;
  if (mode === "clean") return token.clean_text !== null && token.clean_text !== undefined ? token.clean_text : token.text;
  if (mode === "rewritten") {
    return token.written_text !== null && token.written_text !== undefined ? token.written_text : token.text;
  }
  return token.text;
}

function tokenSecondaryText(token: RenderToken, mode: RenderMode, variant: RenderVariant): string | null {
  if (variant !== "dual" && mode !== "dual") return null;
  const spoken = token.spoken_text && token.spoken_text !== token.text ? token.spoken_text : null;
  return spoken;
}

/**
 * Flatten a document into renderable entries. Folded groups collapse to a
 * single marker (fillers/repairs) or to their expanded text (contractions).
 */
export function visibleEntries(document: RenderDocument, options: VisibilityOptions = {}): RenderEntry[] {
  const mode = options.mode ?? document.mode;
  const variant = options.variant ?? "standard";
  const collapsed = new Set(options.collapsedGroups ?? []);
  const groups = foldGroupIndex(document);
  const entries: RenderEntry[] = [];
  const emitted = new Set<string>();

  for (const token of document.tokens) {
    if (options.sentenceId && token.sentence_id !== options.sentenceId) continue;
    const group = token.fold_group_id ? groups.get(token.fold_group_id) ?? null : null;
    const isCollapsed = Boolean(group && collapsed.has(group.id));

    if (group && isCollapsed) {
      const leader = group.leader_token_id ?? group.member_token_ids[0];
      if (token.id !== leader) continue;
      if (emitted.has(group.id)) continue;
      emitted.add(group.id);
      if (group.kind === "contraction") {
        entries.push({
          kind: "token",
          token,
          group,
          text: group.expanded_text ?? token.text,
          secondary: null,
          folded: true,
        });
      } else {
        entries.push({ kind: "fold", group, count: group.member_token_ids.length });
      }
      continue;
    }

    if (token.omitted && (mode === "clean" || mode === "rewritten") && !group) continue;
    let text = tokenDisplayText(token, mode, variant);
    if (text === "" && token.omitted) text = token.text;
    if (text === "") continue;
    entries.push({
      kind: "token",
      token,
      group,
      text,
      secondary: tokenSecondaryText(token, mode, variant),
      folded: false,
    });
  }
  return entries;
}

export function activeTokenId(tokens: RenderToken[], timeMs: number): string | null {
  for (const token of tokens) {
    if (token.start_ms <= timeMs && timeMs < token.end_ms) return token.id;
  }
  return null;
}

export interface TokenInteraction {
  onTokenClick?: (token: RenderToken) => void;
  onAnchorClick?: (token: RenderToken) => void;
}

/** Both the seek callback and the anchor telemetry run for every token click. */
export function activateToken(token: RenderToken, handlers: TokenInteraction): void {
  handlers.onTokenClick?.(token);
  handlers.onAnchorClick?.(token);
}

export function formatMs(value: number): string {
  const total = Math.max(0, Math.round(value));
  const minutes = Math.floor(total / 60000);
  const seconds = Math.floor((total % 60000) / 1000);
  const tenths = Math.floor((total % 1000) / 100);
  return `${minutes}:${seconds.toString().padStart(2, "0")}.${tenths}`;
}

/* ------------------------------------------------------------------ */
/* Reading placeholder corpus: same package, three textual layers.     */
/* ------------------------------------------------------------------ */

interface DemoSentence {
  id: string;
  speaker: string;
  words: { text: string; clean?: string; written?: string; spoken?: string }[];
  fold?: { kind: string; start: number; count: number; label: string; expanded?: string }[];
  toneEnd?: "rise" | "fall" | "neutral";
  depthStart?: number;
  pauseAfter?: Record<number, number>;
  linking?: Record<number, "connected" | "weak">;
  stress?: number[];
}

const DEMO_SENTENCES: DemoSentence[] = [
  {
    id: "rd-s1",
    speaker: "Maya",
    words: [
      { text: "Um,", clean: "", written: "", spoken: "Um" },
      { text: "I", clean: "I", written: "We" },
      { text: "think", clean: "think", written: "believe" },
      { text: "we", clean: "we", written: "we" },
      { text: "should", clean: "should", written: "must" },
      { text: "talk", clean: "talk", written: "address" },
      { text: "about", clean: "about", written: "the" },
      { text: "the", clean: "the", written: "" },
      { text: "customer", clean: "customer", written: "customer" },
      { text: "commitment.", clean: "commitment.", written: "commitment." },
    ],
    fold: [{ kind: "filler", start: 0, count: 1, label: "填充词" }],
    toneEnd: "fall",
    depthStart: 5,
    pauseAfter: { 0: 420 },
    linking: { 6: "weak", 7: "weak" },
    stress: [7, 8],
  },
  {
    id: "rd-s2",
    speaker: "Jon",
    words: [
      { text: "It's", clean: "It is", written: "It is" },
      { text: "uh,", clean: "", written: "", spoken: "uh" },
      { text: "really", clean: "really", written: "" },
      { text: "important", clean: "important", written: "essential" },
      { text: "that", clean: "that", written: "that" },
      { text: "we", clean: "we", written: "we" },
      { text: "own", clean: "own", written: "own" },
      { text: "the", clean: "the", written: "the" },
      { text: "follow-up?", clean: "follow-up?", written: "follow-up?" },
    ],
    fold: [
      { kind: "contraction", start: 0, count: 1, label: "缩略", expanded: "It is" },
      { kind: "filler", start: 1, count: 1, label: "填充词" },
    ],
    toneEnd: "rise",
    depthStart: 3,
    linking: { 6: "connected" },
    stress: [3, 6],
  },
  {
    id: "rd-s3",
    speaker: "Maya",
    words: [
      { text: "Sorry,", clean: "", written: "", spoken: "Sorry" },
      { text: "I", clean: "", written: "" },
      { text: "mean,", clean: "", written: "" },
      { text: "we", clean: "we", written: "We" },
      { text: "made", clean: "made", written: "made" },
      { text: "a", clean: "a", written: "a" },
      { text: "mistake", clean: "mistake", written: "mistake" },
      { text: "and", clean: "and", written: "and" },
      { text: "we", clean: "we", written: "" },
      { text: "fixed", clean: "fixed", written: "corrected" },
      { text: "it.", clean: "it.", written: "it." },
    ],
    fold: [{ kind: "repair", start: 0, count: 3, label: "自我修正" }],
    toneEnd: "fall",
    pauseAfter: { 0: 260, 2: 180 },
    stress: [6, 9],
  },
];

function demoUuid(index: number): string {
  return `00000000-0000-4000-8000-${index.toString(16).padStart(12, "0")}`;
}

const DEMO_SEGMENT_ID = "00000000-0000-4000-8000-00000000a001";

export function buildReadingDemoDocuments(): Record<"faithful" | "clean" | "rewritten", RenderDocument> {
  return {
    faithful: buildDemoDocument("faithful"),
    clean: buildDemoDocument("clean"),
    rewritten: buildDemoDocument("rewritten"),
  };
}

function buildDemoDocument(mode: "faithful" | "clean" | "rewritten"): RenderDocument {
  const tokens: RenderToken[] = [];
  const groups: FoldGroup[] = [];
  let ordinal = 0;
  let uuid = 1;

  DEMO_SENTENCES.forEach((sentence, sentenceIndex) => {
    const startMs = 1800 + sentenceIndex * 4200;
    const step = Math.floor(3200 / sentence.words.length);
    const memberIds: string[] = [];

    sentence.words.forEach((word, wordIndex) => {
      const id = `${sentence.id}-t${String(wordIndex + 1).padStart(2, "0")}`;
      const chosen = mode === "faithful" ? word.text : mode === "clean" ? word.clean ?? word.text : word.written ?? word.text;
      const start = startMs + wordIndex * step;
      const end = start + Math.floor(step * 0.72);
      const fold = sentence.fold?.find((item) => wordIndex >= item.start && wordIndex < item.start + item.count);
      const token: RenderToken = {
        id,
        ordinal,
        sentence_id: sentence.id,
        speaker: sentence.speaker,
        text: word.text,
        spoken_text: word.spoken ?? word.text,
        clean_text: word.clean ?? word.text,
        written_text: word.written ?? word.text,
        start_ms: start,
        end_ms: end,
        anchor: {
          segment_id: DEMO_SEGMENT_ID,
          alignment_unit_id: demoUuid(uuid++),
          start_ms: start,
          end_ms: end,
        },
        tone: wordIndex === sentence.words.length - 1 ? sentence.toneEnd ?? "neutral" : "neutral",
        stress: sentence.stress?.includes(wordIndex) ? "primary" : wordIndex % 4 === 0 ? "secondary" : "none",
        pause_after_ms: sentence.pauseAfter?.[wordIndex] ?? 0,
        flags: [
          ...(fold?.kind === "filler" ? ["filler"] : []),
          ...(fold?.kind === "repair" ? ["repair"] : []),
          ...(fold?.kind === "contraction" ? ["contraction"] : []),
          ...(sentence.linking?.[wordIndex] ? [sentence.linking[wordIndex]!] : []),
        ],
        linking: sentence.linking?.[wordIndex] ?? "none",
        syntax_depth: sentence.depthStart !== undefined && wordIndex >= sentence.depthStart ? 2 : 1,
        fold_group_id: fold ? `fg-${sentence.id}-${fold.kind}` : null,
        is_fold_leader: fold ? wordIndex === fold.start : false,
        omitted: mode !== "faithful" && chosen === "",
      };
      tokens.push(token);
      ordinal += 1;
      if (fold && wordIndex === fold.start) {
        const groupId = `fg-${sentence.id}-${fold.kind}`;
        memberIds.length = 0;
        for (let offset = 0; offset < fold.count; offset += 1) {
          const memberIndex = fold.start + offset;
          const memberId = `${sentence.id}-t${String(memberIndex + 1).padStart(2, "0")}`;
          memberIds.push(memberId);
        }
        groups.push({
          id: groupId,
          kind: fold.kind,
          label: fold.label,
          default_collapsed: mode !== "faithful",
          member_token_ids: [...memberIds],
          leader_token_id: memberIds[0],
          expanded_text: fold.expanded ?? null,
        });
      }
    });
  });

  return {
    contract_version: "1.0.0",
    document_id: `reading:demo:${mode}`,
    source_module: "reading",
    source_id: DEMO_SEGMENT_ID,
    language_tag: "en",
    script: "Latn",
    direction: "ltr",
    mode,
    layers: LAYER_IDS.map((id) => ({
      id,
      label: { tone: "语调", stress: "重音", pause: "停顿", filler: "填充词", repair: "修正", linking: "连读弱读", syntax: "句法层级" }[id],
      enabled: true,
    })),
    tokens,
    fold_groups: groups,
    stats: { tokens: tokens.length, sentences: DEMO_SENTENCES.length, fold_groups: groups.length },
  };
}
