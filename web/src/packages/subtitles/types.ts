/**
 * Subtitle RenderDocument v1.0.0.
 *
 * The contract is data-only: tokens carry text, timing, anchors and visual
 * features; no HTML, class names or styling decisions cross the boundary.
 */

export const RENDER_CONTRACT_VERSION = "1.0.0" as const;

export type RenderMode = "faithful" | "clean" | "dual" | "rewritten";
export type SourceModule = "listening" | "reading" | "speaking";
export type RenderVariant = "standard" | "spoken" | "dual";
export type Tone = "neutral" | "rise" | "fall";
export type Stress = "none" | "primary" | "secondary";
export type Linking = "none" | "connected" | "weak";
export type LayerId = "tone" | "stress" | "pause" | "filler" | "repair" | "linking" | "syntax";

export const LAYER_IDS: readonly LayerId[] = [
  "tone",
  "stress",
  "pause",
  "filler",
  "repair",
  "linking",
  "syntax",
];

export interface TokenAnchor {
  segment_id: string;
  alignment_unit_id: string;
  start_ms: number;
  end_ms: number;
}

export interface RenderToken {
  id: string;
  ordinal: number;
  sentence_id: string;
  speaker: string;
  text: string;
  spoken_text?: string | null;
  clean_text?: string | null;
  written_text?: string | null;
  start_ms: number;
  end_ms: number;
  anchor: TokenAnchor;
  tone?: Tone;
  stress?: Stress;
  pause_after_ms?: number;
  flags?: string[];
  linking?: Linking;
  syntax_depth?: number;
  fold_group_id?: string | null;
  is_fold_leader?: boolean;
  omitted?: boolean;
}

export interface FoldGroup {
  id: string;
  kind: string;
  label: string;
  default_collapsed: boolean;
  member_token_ids: string[];
  leader_token_id?: string | null;
  expanded_text?: string | null;
}

export interface RenderLayer {
  id: LayerId;
  label: string;
  enabled: boolean;
}

export interface RenderDocument {
  contract_version: "1.0.0";
  document_id: string;
  source_module: SourceModule;
  source_id: string;
  language_tag: string;
  script: string;
  direction: "ltr" | "rtl";
  mode: RenderMode;
  layers: RenderLayer[];
  tokens: RenderToken[];
  fold_groups: FoldGroup[];
  stats: Record<string, number>;
}

export type LayerState = Record<LayerId, boolean>;
