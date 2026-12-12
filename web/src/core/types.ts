export type Domain = "listening" | "speaking" | "reading" | "writing" | "guidance";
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
  captions_burned_in?: boolean;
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
  draft?: boolean;
  draft_note?: string | null;
  segment_label?: string | null;
  is_default?: boolean;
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
  translation?: string | null;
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
  draft?: boolean;
  draft_note?: string | null;
  segment_label?: string | null;
  is_default?: boolean;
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

export type ReadingLayer = "faithful" | "clean" | "written";

export interface ReadingMedia {
  kind: "video" | "audio";
  video_url: string | null;
  audio_url: string | null;
  poster_url: string | null;
  duration_seconds: number;
  license_status: string | null;
  license_note: string | null;
  retention_policy: string | null;
  demo_video: boolean;
  non_commercial_demo: boolean;
}

export interface ReadingLayerInfo {
  layer: ReadingLayer;
  status: string;
  source: string;
  generator_version: string;
  stats: Record<string, number>;
}

export interface ReadingDocumentSummary {
  id: string;
  segment_id: string;
  passage_id: string | null;
  transcript_id: string | null;
  title: string;
  language: string;
  level: string | null;
  status: string;
  source_kind: string;
  source_url: string | null;
  license_status: string | null;
  license_note: string | null;
  generation_version: string;
  sentence_count: number;
  token_count: number;
  fold_group_count: number;
  paraphrase_count: number;
  created_at: string;
  updated_at: string;
}

export interface ReadingDocumentDetail extends ReadingDocumentSummary {
  layers: ReadingLayerInfo[];
  media: ReadingMedia;
  corrections_applied: number;
  metadata: Record<string, unknown>;
}

export interface ReadingFoldGroup {
  id: string;
  kind: string;
  label: string;
  default_collapsed: boolean;
  member_token_ids: string[];
  leader_token_id: string | null;
  expanded_text: string | null;
  parent_group_id: string | null;
  level: string;
  sentence_id: string;
  sentence_ordinal: number;
  start_ms: number;
  end_ms: number;
  expand_mode: string;
}

export interface ReadingParaphrase {
  id: string;
  scope: "word" | "chunk" | "sentence";
  sentence_id: string;
  start_token_id: string;
  end_token_id: string;
  source_text: string;
  replacement_text: string;
  rationale: string;
  register: string;
  source: string;
  confidence: number;
  status: string;
  version: string;
  applied: boolean;
}

export interface ReadingComparisonSentence {
  ordinal: number;
  sentence_id: string;
  speaker: string;
  start_ms: number;
  end_ms: number;
  faithful_text: string;
  clean_text: string;
  written_text: string;
  paraphrases: ReadingParaphrase[];
}

export interface ReadingComparison {
  document_id: string;
  generation_version: string;
  sentences: ReadingComparisonSentence[];
  stats: Record<string, number>;
  corrections_applied: number;
}

export interface ReadingCorrection {
  id: string;
  document_id: string;
  layer: ReadingLayer | "all";
  target_type: "token" | "sentence" | "fold_group" | "paraphrase";
  target_id: string;
  field: string;
  old_value: string | null;
  new_value: string;
  status: string;
  note: string | null;
  corrected_by: string | null;
  created_at: string;
}

export type ReadingEventType =
  | "document_open"
  | "layer_switch"
  | "fold_toggle"
  | "token_click"
  | "seek"
  | "comparison_open"
  | "correction_submit"
  | "session_end";

export interface ReadingEventInput {
  client_event_id: string;
  event_type: ReadingEventType;
  content_item_id?: string | null;
  annotation_id?: string | null;
  layer?: ReadingLayer | null;
  fold_group_id?: string | null;
  sentence_id?: string | null;
  token_id?: string | null;
  position_ms?: number | null;
  start_ms?: number | null;
  end_ms?: number | null;
  payload?: Record<string, unknown>;
  client_ts?: string;
}

export interface ReadingEventBatchResult {
  document_id: string;
  session_id: string;
  accepted: number;
  duplicates: number;
  seqs: number[];
}

export type WritingDifficulty = "word" | "short" | "paragraph" | "full";
export type WritingGenre =
  | "personal_narrative"
  | "work"
  | "story"
  | "diary"
  | "topic_response"
  | "retell";
export type WritingSourceModule = "listening" | "reading" | "speaking";
export type WritingItemType = "word" | "chunk" | "sentence";

export interface WritingTargetItem {
  text: string;
  example?: string | null;
  source_module?: WritingSourceModule | null;
  content_item_id?: string | null;
  anchor_id?: string | null;
  item_type?: WritingItemType | null;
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
    word_range?: number[];
    target_items?: string[];
    metric_version?: string;
    not_graded?: string[];
    [key: string]: unknown;
  };
  created_at: string;
  difficulty: WritingDifficulty | null;
  goal: string | null;
  interests: string[];
  target_items: WritingTargetItem[];
  instructions_zh: string | null;
  source: string;
  generator_version: string | null;
  metadata: Record<string, unknown>;
}

export interface WritingLearnedItem {
  source_module: WritingSourceModule;
  content_item_id: string;
  source_id: string;
  anchor_id: string;
  item_type: WritingItemType;
  text: string;
  normalized: string;
  example: string | null;
  source_title: string | null;
  ordinal: number | null;
  start_ms: number | null;
  end_ms: number | null;
  anchor: {
    type?: string;
    id?: string;
    source_module?: WritingSourceModule;
    content_item_id?: string;
    sentence_id?: string | null;
    target_unit_id?: string | null;
    ordinal?: number | null;
    start_ms?: number | null;
    end_ms?: number | null;
  };
}

export interface WritingLearnedItemList {
  total: number;
  items: WritingLearnedItem[];
}

export interface WritingSession {
  id: string;
  prompt_id: string;
  content_item_id: string | null;
  goal: string | null;
  interests: string[];
  status: "active" | "completed" | "abandoned";
  started_at: string;
  last_active_at: string;
  ended_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface WritingDraft {
  id: string;
  session_id: string;
  prompt_id: string;
  version: number;
  content: string;
  word_count: number;
  status: "draft" | "submitted" | "archived";
  metrics: WritingMetrics;
  created_at: string;
  updated_at: string;
}

export interface WritingRevision {
  id: string;
  draft_id: string;
  version: number;
  content: string;
  word_count: number;
  diff: {
    before_words?: number;
    after_words?: number;
    added_words?: number;
    removed_words?: number;
    change_ratio?: number;
    added?: string[];
    removed?: string[];
  };
  metrics: WritingMetrics;
  note: string | null;
  created_at: string;
}

export interface WritingCheck {
  code: string;
  severity: "info" | "warn";
  detail: string;
}

export interface WritingExplanation {
  metric: string;
  label: string;
  formula: string;
  note: string;
}

export interface WritingMetrics {
  metric_version?: string;
  word_count?: number;
  cjk_chars?: number;
  token_count?: number;
  native_ratio?: number;
  sentence_count?: number;
  avg_sentence_length?: number;
  ttr?: number;
  msttr?: number;
  clause_markers?: number;
  clause_markers_per_sentence?: number;
  target_coverage?: number | null;
  target_matched?: string[];
  target_missing?: WritingTargetItem[];
  target_total?: number;
  repeated?: { word: string; count: number; synonyms: string[] }[];
  adjacent_repeats?: string[];
  spelling?: { word: string; suggestion: string }[];
  checks?: WritingCheck[];
  explanations?: WritingExplanation[];
}

export interface WritingFeedback {
  id: string;
  attempt_id: string;
  draft_id: string;
  code: string;
  severity: "info" | "warn";
  message: string;
  suggestion: string;
  evidence: Record<string, unknown>;
  metric: string | null;
  status: "active" | "accepted" | "dismissed";
  created_at: string;
  responded_at: string | null;
}

export interface WritingAttempt {
  id: string;
  session_id: string;
  prompt_id: string;
  draft_id: string;
  revision_id: string;
  metric_version: string;
  metrics: WritingMetrics;
  target_coverage: number | null;
  created_at: string;
}

export interface WritingUsageItem {
  id: string;
  source_module: WritingSourceModule;
  content_item_id: string;
  anchor_id: string;
  item_type: WritingItemType;
  text: string;
  normalized: string;
  used: boolean;
  count: number;
  attempt_id: string | null;
  created_at: string;
}

export interface WritingUsageTarget {
  text: string;
  item_type: WritingItemType | null;
  source_module: WritingSourceModule | null;
  present: boolean;
}

export interface WritingUsageSummary {
  inserted_items: number;
  used_items: number;
  reuse_rate: number | null;
  target_coverage: number | null;
  by_module: Record<string, { inserted: number; used: number }>;
  targets: WritingUsageTarget[];
}

export interface WritingUsageList {
  summary: WritingUsageSummary;
  items: WritingUsageItem[];
}

export interface WritingTrendPoint {
  attempt_id: string;
  revision_id: string;
  version: number;
  created_at: string;
  word_count: number;
  native_ratio: number | null;
  ttr: number | null;
  msttr: number | null;
  avg_sentence_length: number | null;
  target_coverage: number | null;
}

export interface WritingPanel {
  session: WritingSession;
  prompt: WritingPrompt;
  draft: WritingDraft;
  latest_revision: WritingRevision | null;
  revisions: WritingRevision[];
  attempts: WritingAttempt[];
  feedback: WritingFeedback[];
  usage: WritingUsageSummary;
  trend: WritingTrendPoint[];
}

export interface WritingPromptGeneratePayload {
  genre: WritingGenre;
  difficulty: WritingDifficulty;
  goal?: string | null;
  interests?: string[];
  level?: "A1" | "A2" | "B1" | "B2" | "C1" | "C2";
}

export interface WritingSessionCreatePayload {
  prompt_id: string;
  anonymous_id?: string;
  client_session_id?: string;
}

export interface WritingDraftSaveResult {
  draft: WritingDraft;
  revision: WritingRevision | null;
  metrics: WritingMetrics;
  usage: WritingUsageSummary;
}

export interface WritingEvaluateResult {
  attempt: WritingAttempt;
  feedback: WritingFeedback[];
  usage: WritingUsageSummary;
  metrics: WritingMetrics;
}

export interface WritingItemUsageResult {
  item: WritingUsageItem;
  summary: WritingUsageSummary;
}

export interface WritingEventInput {
  client_event_id?: string;
  event_type:
    | "session_open"
    | "session_end"
    | "prompt_generate"
    | "prompt_select"
    | "item_insert"
    | "draft_save"
    | "revision_save"
    | "evaluate"
    | "feedback_action"
    | "source_jump"
    | "metric_view";
  content_item_id?: string | null;
  annotation_id?: string | null;
  prompt_id?: string | null;
  draft_id?: string | null;
  metric_version?: string | null;
  payload?: Record<string, unknown>;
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

export type LanguageStatus = "active" | "stub";
export type CapabilityLevel = "full" | "partial" | "minimal" | "stub" | "none";
export type Proficiency =
  | "beginner"
  | "elementary"
  | "intermediate"
  | "upper_intermediate"
  | "advanced"
  | "native";
export type LearnerRole = "base" | "target";
export type LanguageSwitchRole = "ui" | "base" | "target" | "explanation" | "content";
export type LanguageContentType =
  | "material"
  | "segment"
  | "lexeme"
  | "phrase"
  | "transcript"
  | "reading_document"
  | "writing_prompt"
  | "speaking_segment";

export interface CapabilityClaim {
  level: CapabilityLevel;
  notes: string | null;
  version: string | null;
}

export interface LanguageRegistryEntry {
  code: string;
  name: string;
  native_name: string;
  script: string;
  direction: string;
  version: string;
  status: LanguageStatus;
  fallback: string | null;
  capabilities: Record<string, CapabilityClaim>;
  is_default: boolean;
  ui_key_count: number;
  content_count: number;
  adapter_count: number;
}

export interface LanguageCapabilityResolution {
  capability: string;
  declared_level: CapabilityLevel;
  resolved: boolean;
  resolved_language: string | null;
  effective_level: CapabilityLevel | null;
  version: string | null;
  fallback: boolean;
}

export interface LanguagePackDetail extends LanguageRegistryEntry {
  chain: string[];
  resolved: Record<string, LanguageCapabilityResolution>;
}

export interface LanguageRegistry {
  default_language: string;
  fallback_order: string[];
  capabilities: string[];
  languages: LanguageRegistryEntry[];
}

export interface UiResolve {
  language: string;
  base_language: string;
  chain: string[];
  version: string;
  status: LanguageStatus;
  messages: Record<string, string>;
  key_sources: Record<string, string>;
  fallback_count: number;
  missing_keys: string[];
  key_count: number;
}

export interface LearnerLanguage {
  language: string;
  name: string;
  native_name: string;
  role: LearnerRole;
  proficiency: Proficiency;
  is_primary: boolean;
  status: LanguageStatus;
  since: string;
}

export interface LearnerLanguageInput {
  language: string;
  proficiency?: Proficiency;
  is_primary?: boolean;
}

export interface LanguageSettings {
  owner_type: "user" | "anonymous" | "default";
  persisted: boolean;
  ui_language: string;
  base_language: string;
  target_language: string;
  explanation_language: string;
  content_language: string;
  base_languages: LearnerLanguage[];
  target_languages: LearnerLanguage[];
  fallback_chain: string[];
  warnings: string[];
  updated_at: string | null;
}

export interface LanguageSettingsUpdate {
  anonymous_id?: string;
  ui_language?: string;
  base_languages?: LearnerLanguageInput[];
  target_languages?: LearnerLanguageInput[];
  explanation_language?: string;
  content_language?: string;
  client_event_id?: string;
}

export interface LanguageSwitchInput {
  role: LanguageSwitchRole;
  language: string;
  anonymous_id?: string;
  client_event_id?: string;
}

export interface LanguageContentTag {
  content_type: LanguageContentType;
  content_id: string;
  language: string;
  is_primary: boolean;
  title: string | null;
  metadata: Record<string, unknown>;
}

export interface LanguageContent {
  language: string;
  content_type: LanguageContentType | null;
  total: number;
  counts: Record<string, number>;
  items: LanguageContentTag[];
}

export interface AssessmentAdapter {
  language: string;
  adapter_key: string;
  version: string;
  status: "active" | "stub";
  capabilities: string[];
  description: string | null;
}

export type ResearchConsentAction = "opt_in" | "opt_out" | "withdraw" | "retention_update";
export type ResearchConsentStatus = "not_consented" | "opted_in" | "opted_out" | "withdrawn";

export interface ResearchConsent {
  research_id: string | null;
  status: ResearchConsentStatus;
  data_uses: string[];
  retention_days: number | null;
  policy_version: string;
  effective_at: string | null;
  expires_at: string | null;
  learning_unaffected: boolean;
}

export interface ResearchFlag {
  key: string;
  enabled: boolean;
  variant: string;
  source: "experiment" | "flag" | "default";
  experiment_key: string | null;
  rollout: number;
}

export interface ResearchFlags {
  research_id: string | null;
  flags: Record<string, ResearchFlag>;
}

export interface ResearchExposure {
  recorded: boolean;
  reason: string;
  research_id: string | null;
  experiment_key: string | null;
  variant: string | null;
}

export interface ResearchMetric {
  key: string;
  name: string;
  description: string;
  module: string;
  kind: "north_star" | "module" | "guardrail";
  formula: string;
  numerator: string;
  denominator: string;
  window: string;
  missing_policy: string;
  unit: string;
  direction: "higher_better" | "lower_better";
  version: string;
  owner: string;
  status: "draft" | "active" | "retired";
  sql: string | null;
}

export interface ResearchQualityCheck {
  check_key: string;
  check_date: string;
  module: string;
  severity: "info" | "warn" | "block";
  status: "pass" | "warn" | "fail";
  observed: number | null;
  expected: number | null;
  details: Record<string, unknown>;
  run_at: string;
}

export interface ResearchQualityReport {
  days: number;
  checks: ResearchQualityCheck[];
  event_volume: { day: string; module_id: string; events: number }[];
  summary: {
    by_status: Record<string, number>;
    by_check: Record<string, Record<string, number>>;
    latest_run_at: string | null;
  };
}

export interface ResearchOverview {
  days: number;
  generated_at: string;
  event_volume: { day: string; module_id: string; events: number }[];
  module_usage: { module: string; sessions: number; subjects: number }[];
  quality: {
    checks: ResearchQualityCheck[];
    summary: Record<string, number>;
    latest_run_at: string | null;
  };
  consent: {
    subjects: number;
    with_consent_record: number;
    opted_in: number;
    opted_out: number;
    withdrawn: number;
    not_consented: number;
    consent_rate: number | null;
  };
  exposures: { experiment_key: string; variant_key: string; count: number }[];
  metrics: {
    metric_key: string;
    name: string;
    unit: string;
    direction: string;
    period: string;
    period_start: string;
    module: string;
    value: number | null;
    sample_size: number;
    status: string;
    computed_at: string;
  }[];
  experiments: {
    key: string;
    name: string;
    status: string;
    module: string;
    exposure_counts: Record<string, number>;
    assignment_count: number;
  }[];
  exports: {
    export_key: string;
    kind: string;
    start_date: string;
    end_date: string;
    row_count: number;
    status: string;
    created_at: string;
    completed_at: string | null;
  }[];
  findings: {
    by_status: Record<string, number>;
    published: {
      finding_key: string;
      title: string;
      conclusion: string;
      effect_size: number | null;
      sample_size: number;
      status: string;
      updated_at: string;
    }[];
  };
}

export type GuidanceModuleId = "listening" | "reading" | "speaking";
export type GuidanceLanguage = "zh" | "en";
export type GuidanceConfidence = "high" | "medium" | "low" | "uncertain";
export type GuidanceKnowledgeType = "word" | "chunk" | "grammar" | "phenomenon" | "structure";
export type GuidanceAnchorType = "sentence" | "word" | "chunk" | "token" | "phenomenon" | "unit";
export type GuidanceIntent = "ask" | "map" | "explain" | "research";
export type GuidanceHintAction = "accept" | "later" | "ignore" | "dismiss";

export interface GuidanceAnchor {
  type: GuidanceAnchorType;
  id?: string | null;
  text?: string | null;
  sentence_id?: string | null;
  ordinal?: number | null;
  start_ms?: number | null;
  end_ms?: number | null;
  annotation_id?: string | null;
  metadata?: Record<string, unknown>;
}

export interface GuidanceLastAttempt {
  attempt_id?: string | null;
  score?: number | null;
  confidence?: number | null;
  dimension?: string | null;
  feedback?: string | null;
}

export interface GuidanceLearner {
  goal?: string | null;
  interests: string[];
  level?: string | null;
}

export interface GuidanceSession {
  id: string;
  module_id: GuidanceModuleId;
  content_item_id: string;
  language: GuidanceLanguage;
  context: Record<string, unknown>;
  context_hash: string;
  hints_enabled: boolean;
  status: "active" | "ended";
  last_active_at: string;
  created_at: string;
}

export interface GuidanceSessionCreate {
  module_id: GuidanceModuleId;
  content_item_id: string;
  anchor?: GuidanceAnchor | null;
  layer?: string | null;
  fold_state?: Record<string, unknown>;
  last_attempt?: GuidanceLastAttempt | null;
  learner?: GuidanceLearner | null;
  language?: GuidanceLanguage;
  client_session_id?: string;
  anonymous_id?: string;
}

export interface GuidanceSessionPatch {
  language?: GuidanceLanguage;
  hints_enabled?: boolean;
  anchor?: GuidanceAnchor | null;
  layer?: string | null;
  fold_state?: Record<string, unknown> | null;
  last_attempt?: GuidanceLastAttempt | null;
  learner?: GuidanceLearner | null;
}

export interface GuidanceMapSection {
  label: string;
  kind: "opening" | "qa" | "closing" | "focus" | "practice" | "attempt";
  ordinal_start: number;
  ordinal_end: number;
  start_ms: number;
  end_ms: number;
  summary: string;
  key_points: string[];
  question: string | null;
}

export interface GuidanceGlobalMap {
  language: GuidanceLanguage;
  title: string;
  overview: string;
  duration_ms: number;
  sentence_count: number;
  sections: GuidanceMapSection[];
  questions: string[];
  source: GuidanceModuleId;
}

export interface GuidanceExplanation {
  language: GuidanceLanguage;
  anchor_type: GuidanceAnchorType;
  text: string;
  what: string;
  why: string;
  action: string;
  sentence_ordinal: number | null;
  start_ms: number | null;
  end_ms: number | null;
  knowledge_entry_id: string | null;
  confidence: GuidanceConfidence | null;
}

export interface GuidanceKnowledgeCard {
  id: string;
  term: string;
  type: GuidanceKnowledgeType;
  language: string;
  pronunciation: string | null;
  definition: string;
  morphology: Record<string, unknown>;
  word_family: string[];
  etymology: Record<string, unknown>;
  synonyms: string[];
  antonyms: string[];
  register_culture: Record<string, unknown>;
  usage_examples: Record<string, unknown>[];
  sources: Record<string, unknown>[];
  confidence: GuidanceConfidence;
  evidence: Record<string, unknown>[];
}

export interface GuidanceKnowledgeEntry extends GuidanceKnowledgeCard {
  definitions: Record<string, unknown>[];
  notes: string | null;
}

export interface GuidanceHint {
  id: string;
  session_id: string;
  kind: "replay" | "pause" | "low_score" | "skip" | "confusion";
  trigger: "user" | "proactive";
  prompt: string;
  anchor: Record<string, unknown>;
  actions: string[];
  status: "shown" | "accepted" | "ignored" | "later" | "dismissed";
  dedupe_key: string;
  knowledge_entry_id: string | null;
  confidence: GuidanceConfidence | null;
  created_at: string;
  responded_at: string | null;
}

export interface GuidanceMessage {
  id: string;
  role: "user" | "assistant" | "system";
  intent: string;
  content: string;
  language: GuidanceLanguage;
  anchor: Record<string, unknown>;
  knowledge_entry_id: string | null;
  created_at: string;
}

export interface GuidanceExchange {
  session: GuidanceSession;
  messages: GuidanceMessage[];
  reply: GuidanceMessage;
  global_map: GuidanceGlobalMap;
  explanation: GuidanceExplanation;
  research: GuidanceKnowledgeCard[];
}

export interface GuidancePanel {
  session: GuidanceSession;
  context: Record<string, unknown>;
  global_map: GuidanceGlobalMap;
  explanation: GuidanceExplanation;
  research: GuidanceKnowledgeCard[];
  hints: GuidanceHint[];
  messages: GuidanceMessage[];
}

export interface GuidanceHintEvaluate {
  hint: GuidanceHint | null;
  reason: "created" | "existing" | "cooldown" | "disabled" | "below_threshold" | "dismissed";
  cooldown_seconds: number;
}

export interface GuidanceFeedbackResult {
  id: string;
  session_id: string;
  rating: "useful" | "not_useful";
  created_at: string;
}

export interface GuidanceKnowledgeList {
  total: number;
  items: GuidanceKnowledgeEntry[];
}

export interface GuidanceEventInput {
  client_event_id: string;
  event_type:
    | "session_open"
    | "session_close"
    | "message_user"
    | "message_assistant"
    | "hint_shown"
    | "hint_action"
    | "feedback"
    | "knowledge_open"
    | "language_switch"
    | "tab_view"
    | "anchor_open"
    | "ask_submit";
  content_item_id?: string | null;
  annotation_id?: string | null;
  trigger?: "user" | "proactive";
  knowledge_entry_id?: string | null;
  confidence?: GuidanceConfidence | null;
  payload?: Record<string, unknown>;
}

export type OnboardingModule = "listening" | "reading" | "speaking" | "writing";

export interface OnboardingState {
  module_id: OnboardingModule;
  content_item_id: string;
  status: "completed" | "skipped" | null;
  version: string | null;
  owner_type: "user" | "anonymous";
  updated_at: string | null;
}

export type HintStatus = "seen" | "dismissed" | "acted";

export interface HintStateItem {
  module_id: OnboardingModule;
  content_item_id: string;
  hint_key: string;
  status: HintStatus;
  version: string;
  seen_count: number;
  last_shown_at: string | null;
  cooldown_until: string | null;
  updated_at: string;
  owner_type: "user" | "anonymous";
}

export interface HintStateList {
  items: HintStateItem[];
}
