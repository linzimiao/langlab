export type Lens = "preview" | "learn" | "review" | "recite" | "create";

export type StructuralLevel =
  | "material"
  | "chapter"
  | "paragraph"
  | "sentence"
  | "chunk"
  | "word"
  | "morpheme"
  | "letter_cluster";

export type Level = StructuralLevel;

export type TimingSource =
  | "own"
  | "asr"
  | "forced_alignment"
  | "seed_interpolated"
  | "inherited"
  | "unknown";

export type SubtitleMode = "flow" | "caption" | "original" | "off";
export type CaptionPlacement = "overlay" | "below";
export type MediaSource = "video" | "audio";

export interface SummaryAttachment {
  scope: "material" | "chapter" | "paragraph";
  scopeUid: string;
  contentVersionId: string;
  title: string | null;
  body: string;
  source: "seed" | "human" | "ai";
  derived: true;
}

export interface DisplayCue {
  cueId: string;
  sentenceUid: string;
  startMs: number;
  endMs: number;
  lines: string[];
  charRanges: { start: number; end: number }[];
}

export type OverlayMode = "hidden" | "peek" | "pinned";
export type ZoomLevel = "L0" | "L1" | "L2" | "L3" | "L4";
export type SelectionSource = "canvas" | "stage" | "restore" | "keyboard";

export interface Definition {
  versionId: string;
  versionNo: number;
  publishedAt: string | null;
  status?: string;
  published?: boolean;
  key?: string;
  type?: string | null;
  gloss?: string | null;
  definition?: string | null;
  language?: string | null;
  [key: string]: unknown;
}

export interface TreeNode {
  uid: string;
  parentUid: string | null;
  level: Level;
  ordinal: number;
  stableKey: string;
  startMs: number | null;
  endMs: number | null;
  timingSource?: TimingSource;
  charStart: number | null;
  charEnd: number | null;
  text: string | null;
  label: string | null;
  definitionRef: string | null;
  definition: Definition | null;
  virtual: boolean;
  overlayId: string | null;
  noteCount?: number;
  masked?: boolean;
  childCount?: number;
  hasChildren?: boolean;
  speakerId?: string | null;
  speakerLabel?: string | null;
  speakerColorToken?: string | null;
  overlap?: boolean;
  startTokenOrdinal?: number | null;
  endTokenOrdinal?: number | null;
  metadata?: Record<string, unknown>;
  memberUids?: string[];
}

export interface MediaInfo {
  video: string;
  audio: string;
  poster: string;
  captionsBurnedIn?: boolean;
  burnedInMask?: { topPct: number; heightPct: number };
  captionPlacementDefault?: CaptionPlacement;
  revision?: string | null;
}

export interface Material {
  id: string;
  segmentId: string;
  title: string;
  summary: string;
  durationMs: number;
  videoTitle?: string;
  versionId: string;
  versionNo: number;
  demoStructure: boolean;
  draft?: boolean;
  draftNote?: string | null;
  segmentLabel?: string | null;
  isDefault?: boolean;
  media: MediaInfo;
}

export interface StructureVersion {
  id: string;
  versionNo: number;
  status: string;
  publishedAt: string | null;
  demoStructure: boolean;
  payload: Record<string, unknown>;
}

export interface AnnotationTarget {
  segmentUid: string;
  contentVersionId: string;
  level: Level;
  startMs: number | null;
  endMs: number | null;
  charStart: number | null;
  charEnd: number | null;
  surface: string | null;
}

export interface Annotation {
  id: string;
  kind: "note" | "question" | "mask" | "split" | "merge" | "bookmark" | "proposal";
  body: string | null;
  payload: Record<string, unknown>;
  status: string;
  createdAt: string;
  contentVersionId?: string;
  basedOnOldVersion: boolean;
  targets: AnnotationTarget[];
}

export interface StructureOp {
  op: "split" | "merge";
  parentUid?: string;
  boundaryMs?: number;
  leftChildUids?: string[];
  rightChildUids?: string[];
  memberUids?: string[];
  mergedUid?: string;
  range?: { startMs: number; endMs: number };
}

export interface Overlay {
  id: string;
  kind: string;
  lens: string | null;
  baseVersionId: string;
  origin: "personal" | "suggested" | "published";
  status: "draft" | "submitted" | "accepted" | "rejected";
  proposedChange: { ops?: StructureOp[] };
  overlay: Record<string, unknown>;
  basedOnOldVersion: boolean;
  active: boolean;
  createdAt: string;
}

export interface AppliedEdit {
  overlayId: string;
  op: "split" | "merge";
  parentUid?: string;
  virtualUids?: string[];
  memberUids?: string[];
  virtualUid?: string;
  boundaryMs?: number;
  range?: { startMs: number; endMs: number };
}

export interface StructureWarning {
  code: "gap" | "overlap";
  overlayId: string;
  parentUid: string;
  fromMs: number;
  toMs: number;
}

export interface DemoQuestion {
  id: string;
  question: string;
  answer: string;
  anchor_uid: string;
  answer_source_segment_uid?: string;
  confidence?: number;
}

export interface Speaker {
  id: string;
  name?: string | null;
  label?: string | null;
  role?: string | null;
  color_token?: string | null;
  colorToken?: string | null;
  ordinal?: number;
}

export interface TreeResponse {
  content_version: string;
  contentVersion?: string;
  stale: boolean;
  selection_token?: number;
  selectionToken?: number;
  material: Material;
  version: StructureVersion;
  currentVersionId: string;
  currentVersionNo: number;
  isHistorical: boolean;
  nodes: TreeNode[];
  annotations: Annotation[];
  overlays: Overlay[];
  appliedEdits: AppliedEdit[];
  warnings?: StructureWarning[];
  summaries?: SummaryAttachment[];
  questions?: DemoQuestion[];
  speakers?: Speaker[];
  demo?: boolean;
  totalCount?: number;
  loadedCount?: number;
  levelCounts?: Record<string, number>;
  depth?: number | null;
  transcript?: TranscriptPayload | TranscriptToken[];
}

export interface TranscriptToken {
  uid: string;
  sentenceUid: string;
  sentence_uid?: string;
  parentUid?: string | null;
  text: string;
  startMs: number | null;
  endMs: number | null;
  start_ms?: number | null;
  end_ms?: number | null;
  charStart: number | null;
  charEnd: number | null;
  char_start?: number | null;
  char_end?: number | null;
  ordinal?: number;
  timingSource?: TimingSource;
  interpolated?: boolean;
}

export interface TimedToken extends TranscriptToken {
  fromMs: number;
  toMs: number;
  interpolated: boolean;
}

export interface TranscriptSentence {
  uid: string;
  ordinal: number;
  speakerId: string | null;
  speaker_id: string | null;
  speaker_label: string | null;
  speakerLabel: string | null;
  color_token: string | null;
  colorToken: string | null;
  overlap: boolean;
  start_ms: number | null;
  end_ms: number | null;
  startMs: number | null;
  endMs: number | null;
  text: string;
  translationZh?: string | null;
  tokens: TranscriptToken[];
}

export interface TranscriptPayload {
  tokens: TranscriptToken[];
  sentences: TranscriptSentence[];
  speakers?: Speaker[];
}

export interface RangeSnapshot {
  startMs: number;
  endMs: number;
  startTokenOrdinal?: number;
  endTokenOrdinal?: number;
  charStart?: number;
  charEnd?: number;
}

export interface SelectionState {
  targetIds: string[];
  ranges: Record<string, RangeSnapshot>;
  mode: "single";
  contentVersionId: string;
  source: SelectionSource;
}

export interface SelectionResolution {
  status: "none" | "exact" | "moved" | "missing" | "stale";
  uid?: string;
  detail?: string;
}

export interface Viewport {
  cx: number;
  cy: number;
  zoom: number;
}

export type PanelTab = "object" | "notes" | "l4";

export interface PanelState {
  inspectorOpen: boolean;
  activeTab: PanelTab;
}

export interface ViewState {
  overlayMode: OverlayMode;
  panel: PanelState;
  viewport: Viewport;
  zoomLevel: ZoomLevel;
  expandedNodeIds: string[];
  focusNodeId: string | null;
  selection: SelectionState | null;
  playheadMs: number;
  follow: boolean;
  layout: { splitPct: number };
  subtitleMode: SubtitleMode;
  showTranslation: boolean;
  captionPlacement: CaptionPlacement;
  timingCalibration: { offsetMs: number; scale: number };
  mediaSource: MediaSource;
  updatedAt?: string;
}

export interface LoopState {
  startMs: number;
  endMs: number;
}

export interface PlaybackSnapshot {
  playheadMs: number;
  playing: boolean;
  rate: number;
  loop: LoopState | null;
  follow: boolean;
  durationMs: number;
  ready: boolean;
}

export interface ViewerStateResponse {
  state: ViewState;
  content_version: string;
  contentVersion?: string;
  stale: boolean;
  saved: boolean;
  updatedAt: string | null;
}

export interface Waveform {
  buckets: number;
  peaks: number[];
}
