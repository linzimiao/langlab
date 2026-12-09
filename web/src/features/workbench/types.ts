export type Lens = "preview" | "learn" | "review" | "recite" | "create";

export type Level =
  | "material"
  | "summary"
  | "chapter"
  | "paragraph"
  | "sentence"
  | "chunk"
  | "word"
  | "morpheme"
  | "letter_cluster";

export interface Definition {
  versionId: string;
  versionNo: number;
  publishedAt: string | null;
  key: string;
  type: string | null;
  gloss: string | null;
  definition: string | null;
  language: string | null;
}

export interface TreeNode {
  uid: string;
  parentUid: string | null;
  level: Level;
  ordinal: number;
  stableKey: string;
  startMs: number | null;
  endMs: number | null;
  charStart: number | null;
  charEnd: number | null;
  text: string | null;
  label: string | null;
  definitionRef: string | null;
  definition: Definition | null;
  virtual: boolean;
  overlayId: string | null;
  noteCount: number;
  masked: boolean;
  childCount?: number;
  hasChildren?: boolean;
}

export interface MediaInfo {
  video: string;
  audio: string;
  poster: string;
}

export interface Material {
  id: string;
  segmentId: string;
  title: string;
  summary: string;
  durationMs: number;
  videoTitle: string;
  versionId: string;
  versionNo: number;
  demoStructure: boolean;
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
}

export interface TreeResponse {
  material: Material;
  version: StructureVersion;
  currentVersionId: string;
  currentVersionNo: number;
  isHistorical: boolean;
  nodes: TreeNode[];
  annotations: Annotation[];
  overlays: Overlay[];
  appliedEdits: AppliedEdit[];
  totalCount?: number;
  loadedCount?: number;
  levelCounts?: Record<string, number>;
  depth?: number | null;
  transcript?: TranscriptToken[];
}

export interface TranscriptToken {
  uid: string;
  sentenceUid: string;
  text: string;
  startMs: number | null;
  endMs: number | null;
  charStart: number | null;
  charEnd: number | null;
}

export interface TimedToken extends TranscriptToken {
  fromMs: number;
  toMs: number;
  interpolated: boolean;
}

export interface StartIntent {
  uid: string;
  level: Level;
  startMs: number;
  endMs?: number | null;
  text?: string | null;
  label?: string | null;
  setAt?: string;
}

export interface LearningGoal {
  listenTarget: number;
  markTarget: number;
}

export interface LearningState {
  goal: LearningGoal;
  listen: number;
  completedAt?: string | null;
}

export interface Viewport {
  cx: number;
  cy: number;
  zoom: number;
}

export interface Selection {
  uid: string;
  level: Level;
}

export interface Tracks {
  video: boolean;
  audio: boolean;
  text: boolean;
}

export interface ViewerState {
  activeLens: Lens;
  viewportByLens: Record<string, Viewport>;
  selection: Selection | null;
  playheadMs: number;
  tracks: Tracks;
  collapsedUids: string[];
  startIntent?: StartIntent | null;
  learningState?: LearningState | Record<string, never>;
  rate?: number;
  saved?: boolean;
  updatedAt?: string;
}

export interface Waveform {
  buckets: number;
  peaks: number[];
}
