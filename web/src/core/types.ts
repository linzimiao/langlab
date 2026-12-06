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
}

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
