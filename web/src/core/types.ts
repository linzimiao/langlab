export type Domain = "listening" | "speaking" | "reading" | "writing";
export type Level = "word" | "chunk" | "sentence" | "phenomenon";
export type SubtitleMode = "standard" | "spoken" | "dual" | "off";

export interface Capability {
  domain: Domain;
  status: "mvp" | "skeleton";
  maturity: string;
  tables: string[];
  endpoints: string[];
  features: string[];
  next_steps: string[];
}

export interface Playback {
  speeds: number[];
  default_speed: number;
  min_speed: number;
  max_speed: number;
  speed_step: number;
}

export interface MediaInfo {
  kind: "video" | "audio";
  video_url: string | null;
  audio_url: string | null;
  poster_url: string | null;
  duration_seconds: number;
  license_status: string;
  retention_policy: string;
  license_note: string | null;
  demo_video: boolean;
  demo_audio: boolean;
}

export interface Segment {
  id: string;
  idx: number;
  title: string | null;
  summary: string | null;
  start_seconds: number;
  end_seconds: number;
  duration_seconds: number;
  source_title: string;
  source_url: string;
  channel_name: string | null;
  speaker_names: string[];
}

export interface WordAnchor {
  id: string;
  occurrence_id: string;
  idx: number;
  surface: string;
  start: number;
  end: number;
  confidence: number | null;
  is_uncertain: boolean;
}

export interface AlignmentUnit {
  id: string;
  level: Level;
  parent_id: string | null;
  ordinal: number;
  start: number;
  end: number;
  text: string;
  spoken_text: string | null;
  phenomenon_kind: string | null;
  source: string;
  confidence: number | null;
  is_verified: boolean;
  word_occurrence_ids: string[];
  note: string | null;
}

export interface Cue {
  id: string;
  idx: number;
  utterance_id: string;
  speaker: string;
  speaker_color: string | null;
  start: number;
  end: number;
  text: string;
  spoken_text: string;
  words: WordAnchor[];
  phenomena: AlignmentUnit[];
}

export interface Preview {
  id: string;
  segment_id: string;
  version: string;
  title: string;
  summary: string;
  structure: PreviewSection[];
  key_points: KeyPoint[];
  quiz: QuizQuestion[];
  mind_map: MindMap;
  glossary: GlossaryItem[];
  estimated_seconds: number | null;
  status: string;
}

export interface PreviewSection {
  label?: string;
  start?: number;
  end?: number;
  gist?: string;
  text?: string;
}

export interface KeyPoint {
  text?: string;
  standard?: string;
  spoken?: string;
  start?: number;
  end?: number;
}

export interface QuizQuestion {
  id?: string;
  question?: string;
  options?: string[];
  answer_index?: number;
  explanation?: string;
  start?: number;
  end?: number;
}

export interface MindMapBranch {
  label?: string;
  note?: string;
  start?: number;
  children?: MindMapBranch[];
}

export interface MindMap {
  root?: string;
  branches?: MindMapBranch[];
}

export interface GlossaryItem {
  term?: string;
  zh?: string;
  note?: string;
}

export interface LevelCounts {
  word: number;
  chunk: number;
  sentence: number;
  phenomenon: number;
}

export interface PlayerData {
  segment: Segment;
  media: MediaInfo;
  playback: Playback;
  levels: LevelCounts;
  cues: Cue[];
  units: AlignmentUnit[];
  preview: Preview | null;
  generated_at: string;
}

export interface SegmentListItem {
  id: string;
  idx: number;
  title: string | null;
  summary: string | null;
  duration_seconds: number;
  source_title: string;
  license_status: string;
  retention_policy: string;
  preview_ready: boolean;
  alignment_ready: boolean;
  sentence_count: number;
  session_count: number;
}

export interface ListeningSession {
  id: string;
  segment_id: string;
  user_id: string | null;
  anonymous_id: string | null;
  practice_session_id: string | null;
  status: string;
  preview_mode: string;
  started_at: string;
  ended_at: string | null;
}

export type EventType =
  | "session_start"
  | "preview_open"
  | "preview_section"
  | "preview_quiz_answer"
  | "preview_skip"
  | "preview_complete"
  | "play"
  | "pause"
  | "seek"
  | "rate_change"
  | "subtitle_mode"
  | "level_mode"
  | "unit_click"
  | "loop_start"
  | "loop_complete"
  | "replay"
  | "sentence_complete"
  | "feedback"
  | "session_end";

export interface ClientEvent {
  client_event_id: string;
  event_type: EventType;
  alignment_unit_id?: string | null;
  level?: Level | null;
  position_ms?: number | null;
  start_ms?: number | null;
  end_ms?: number | null;
  playback_rate?: number | null;
  loop_count?: number | null;
  subtitle_mode?: SubtitleMode | null;
  level_mode?: Level | null;
  reason_code?: string | null;
  payload?: Record<string, unknown>;
  client_ts?: string;
}

export interface ReadingPassage {
  id: string;
  segment_id: string | null;
  title: string;
  body: string;
  language: string;
  level: string | null;
  source: string;
  created_at: string;
}

export interface WritingPrompt {
  id: string;
  title: string;
  prompt: string;
  genre: string;
  level: string | null;
  source_segment_id: string | null;
  rubric: {
    task?: string;
    criteria?: { name: string; weight: number; checks?: string[] }[];
    [key: string]: unknown;
  };
  created_at: string;
}

export interface SpeakingPrompt {
  id: string;
  segment_id: string;
  source_title: string;
  text: string;
  spoken_text: string | null;
  start_seconds: number;
  end_seconds: number;
  duration_seconds: number;
  speaker: string;
  level: string;
  is_verified?: boolean;
}

export type SpeakingDirection = "forward" | "reverse";
export type SpeakingRetention = "ephemeral" | "saved";
export type SpeakingDimension = "segmental" | "prosody" | "fluency" | "completeness";

export interface SpeakingPracticeTarget {
  unit_id: string;
  level: Level;
  text: string;
  spoken_text: string | null;
  start_ms: number;
  end_ms: number;
  duration_ms: number;
  audio_url: string;
  is_verified: boolean;
  verification: string;
}

export interface SpeakingWord {
  text: string;
  start_ms: number;
  end_ms: number;
}

export interface SpeakingRubricDimension {
  id: SpeakingDimension;
  weight: number;
  label: string;
}

export interface SpeakingReferenceFrame {
  t_ms: number;
  rms: number;
  f0: number;
  bands: number[];
}

export interface SpeakingReferenceSummary {
  voiced_ratio: number;
  pause_count: number;
  pause_ratio: number;
  syllable_rate: number;
  f0_mean: number;
  f0_std: number;
  energy_peak: number;
}

export interface SpeakingReferencePreview {
  feature_version: string;
  frame_hop_ms: number;
  duration_ms: number;
  frames: SpeakingReferenceFrame[];
  summary: SpeakingReferenceSummary;
}

export interface SpeakingPractice {
  segment_id: string;
  target: SpeakingPracticeTarget;
  words: SpeakingWord[];
  direction: SpeakingDirection;
  playback: { min: number; max: number; step: number; default: number };
  rubric: {
    version: string;
    dimensions: SpeakingRubricDimension[];
    direction_note: string;
  };
  feature_version: string;
  model_version: string;
  reference: SpeakingReferencePreview | null;
  scoring_available: boolean;
  reverse_experimental: boolean;
  verification_warning: string | null;
}

export interface SpeakingVoiceFeatures {
  feature_version: string;
  sample_rate: number;
  duration_ms: number;
  frame_hop_ms: number;
  rms: number[];
  f0: number[];
  bands: number[][];
}

export interface SpeakingDimensionScore {
  dimension: SpeakingDimension;
  score: number;
  weight: number;
  confidence: number;
  evidence: Record<string, unknown>;
}

export interface SpeakingFeedback {
  id: string;
  dimension: SpeakingDimension;
  severity: string;
  start_ms: number | null;
  end_ms: number | null;
  token_ref: string | null;
  message_key: string;
  params: Record<string, unknown>;
  suggestion: string;
  status: string;
}

export interface SpeakingWordHeat {
  text: string;
  start_ms: number;
  end_ms: number;
  score: number;
}

export interface SpeakingComparePoint {
  t: number;
  ref_rms: number;
  user_rms: number;
  ref_f0: number;
  user_f0: number;
}

export interface SpeakingAttempt {
  id: string;
  session_id: string;
  client_attempt_id: string;
  target_id: string;
  target_unit_id: string;
  direction: SpeakingDirection;
  playback_rate: number;
  duration_ms: number;
  status: string;
  rubric_version: string;
  model_version: string;
  feature_version: string;
  feedback_version: string;
  overall: number | null;
  confidence: number | null;
  low_confidence: boolean;
  scores: SpeakingDimensionScore[];
  feedback: SpeakingFeedback[];
  feedback_due: boolean;
  feedback_hold_message: string | null;
  next_feedback_in: number;
  attempts_in_session: number;
  word_heatmap: SpeakingWordHeat[];
  compare: { points: SpeakingComparePoint[] };
  retention: SpeakingRetention;
  audio_saved: boolean;
  duplicate: boolean;
  created_at: string;
}

export interface SpeakingAttemptSummary {
  id: string;
  direction: SpeakingDirection;
  playback_rate: number;
  duration_ms: number;
  overall: number | null;
  confidence: number | null;
  low_confidence: boolean;
  feedback_due: boolean;
  retention: SpeakingRetention;
  created_at: string;
}

export interface SpeakingAttemptHistory {
  target_unit_id: string;
  count: number;
  items: SpeakingAttemptSummary[];
}

export type SpeakingActionType = "retry" | "accept" | "dismiss" | "skip" | "self_rate" | "compare_open";

export interface SpeakingAction {
  id: string;
  attempt_id: string;
  feedback_id: string | null;
  action: string;
  self_rating: number | null;
  new_attempt_id: string | null;
  client_action_id: string;
  duplicate: boolean;
  created_at: string;
}

export type SpeakingEventType =
  | "speaking_practice_open"
  | "speaking_target_select"
  | "speaking_direction_change"
  | "speaking_record_start"
  | "speaking_record_stop"
  | "speaking_attempt_scored"
  | "speaking_self_assess"
  | "speaking_compare_open"
  | "speaking_feedback_action";

export interface LanguageInfo {
  tag: string;
  name: string;
  native_name: string;
  script: string;
  direction: string;
  version: string;
  fallback: string;
  capabilities: string[];
}

export interface LanguagePackManifest extends LanguageInfo {
  resolved: Record<string, { supported: boolean; resolved_tag: string | null; capability: string }>;
}
