import type { ModuleManifest } from "./modules/types";
import type { LayerId, RenderDocument, RenderMode } from "../packages/subtitles/types";
import type {
  AlignmentUnit,
  Capability,
  ClientEvent,
  Domain,
  LanguageInfo,
  LanguagePackManifest,
  ListeningSession,
  PlayerData,
  ReadingPassage,
  SegmentListItem,
  SpeakingAction,
  SpeakingActionType,
  SpeakingAttempt,
  SpeakingAttemptHistory,
  SpeakingDirection,
  SpeakingEventType,
  SpeakingPractice,
  SpeakingPrompt,
  SpeakingVoiceFeatures,
  WritingPrompt,
} from "./types";

const BASE = (import.meta.env.VITE_API_BASE ?? "").replace(/\/$/, "");

export class ApiError extends Error {
  status: number;
  code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

interface RequestOptions {
  method?: string;
  body?: unknown;
  keepalive?: boolean;
}

function csrfHeaders(): Record<string, string> {
  if (typeof document === "undefined") return {};
  const match = document.cookie.match(/(?:^|;\s*)langlab_csrf=([^;]+)/);
  return match ? { "x-csrf-token": decodeURIComponent(match[1]) } : {};
}

async function parseError(response: Response): Promise<ApiError> {
  let code = `http_${response.status}`;
  let message = response.statusText || "request failed";
  try {
    const payload = await response.json();
    code = payload?.error?.code ?? code;
    message = payload?.error?.message ?? message;
  } catch {
    /* non-JSON error body */
  }
  return new ApiError(response.status, code, message);
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = options.method ?? "GET";
  const response = await fetch(`${BASE}${path}`, {
    method,
    headers:
      options.body === undefined
        ? undefined
        : { "content-type": "application/json", ...(method === "GET" ? {} : csrfHeaders()) },
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
    keepalive: options.keepalive,
  });
  if (!response.ok) throw await parseError(response);
  return (await response.json()) as T;
}

export const api = {
  capability(domain: Domain) {
    return request<Capability>(`/api/v1/${domain}/capabilities`);
  },
  segments() {
    return request<SegmentListItem[]>("/api/v1/listening/segments");
  },
  player(segmentId: string) {
    return request<PlayerData>(`/api/v1/listening/segments/${segmentId}/player`);
  },
  alignments(segmentId: string, level: string) {
    return request<{ segment_id: string; level: string; total: number; items: AlignmentUnit[] }>(
      `/api/v1/listening/segments/${segmentId}/alignments?level=${level}`,
    );
  },
  createSession(payload: {
    segment_id: string;
    anonymous_id?: string;
    preview_mode: "none" | "full" | "skipped" | "partial";
    client?: Record<string, unknown>;
  }) {
    return request<ListeningSession>("/api/v1/listening/sessions", { method: "POST", body: payload });
  },
  sendEvents(sessionId: string, anonymousId: string, events: ClientEvent[], keepalive = false) {
    return request<{ accepted: number; duplicates: number }>(`/api/v1/listening/sessions/${sessionId}/events`, {
      method: "POST",
      body: { anonymous_id: anonymousId, events },
      keepalive,
    });
  },
  endSession(sessionId: string, anonymousId: string) {
    return request<ListeningSession>(`/api/v1/listening/sessions/${sessionId}?anonymous_id=${anonymousId}`, {
      method: "PATCH",
      body: {},
      keepalive: true,
    });
  },
  readingPassages() {
    return request<ReadingPassage[]>("/api/v1/reading/passages");
  },
  writingPrompts() {
    return request<WritingPrompt[]>("/api/v1/writing/prompts");
  },
  speakingPrompts(limit = 20) {
    return request<SpeakingPrompt[]>(`/api/v1/speaking/prompts?limit=${limit}`);
  },
  speakingPractice(
    segmentId: string,
    direction: SpeakingDirection,
    level: string,
    targetUnitId?: string,
  ) {
    const params = new URLSearchParams({ direction, level });
    if (targetUnitId) params.set("target_unit_id", targetUnitId);
    return request<SpeakingPractice>(
      `/api/v1/speaking/segments/${segmentId}/practice?${params.toString()}`,
    );
  },
  speakingAttempt(payload: {
    session_id: string;
    client_attempt_id: string;
    anonymous_id?: string;
    target_unit_id: string;
    direction: SpeakingDirection;
    playback_rate: number;
    duration_ms: number;
    rubric_version: string;
    retention: "ephemeral" | "saved";
    experiment_id?: string;
    variant?: string;
    features: SpeakingVoiceFeatures;
  }) {
    return request<SpeakingAttempt>("/api/v1/speaking/attempts", {
      method: "POST",
      body: payload,
    });
  },
  speakingAttemptById(attemptId: string, anonymousId: string) {
    return request<SpeakingAttempt>(
      `/api/v1/speaking/attempts/${attemptId}?anonymous_id=${encodeURIComponent(anonymousId)}`,
    );
  },
  speakingHistory(targetUnitId: string, anonymousId: string, sessionId?: string) {
    const params = new URLSearchParams({
      target_unit_id: targetUnitId,
      anonymous_id: anonymousId,
    });
    if (sessionId) params.set("session_id", sessionId);
    return request<SpeakingAttemptHistory>(
      `/api/v1/speaking/attempts?${params.toString()}`,
    );
  },
  speakingAction(
    attemptId: string,
    anonymousId: string,
    payload: {
      client_action_id: string;
      action: SpeakingActionType;
      feedback_id?: string;
      self_rating?: number;
      new_attempt_id?: string;
      metadata?: Record<string, unknown>;
    },
  ) {
    return request<SpeakingAction>(
      `/api/v1/speaking/attempts/${attemptId}/actions?anonymous_id=${encodeURIComponent(anonymousId)}`,
      { method: "POST", body: payload },
    );
  },
  speakingEvents(payload: {
    session_id: string;
    anonymous_id: string;
    events: {
      client_event_id: string;
      event_type: SpeakingEventType;
      experiment_id?: string;
      variant?: string;
      content_item_id?: string;
      annotation_id?: string;
      model_version?: string;
      payload?: Record<string, unknown>;
    }[];
  }) {
    return request<{ accepted: number; duplicates: number; event_ids: string[] }>(
      "/api/v1/speaking/events",
      { method: "POST", body: payload, keepalive: true },
    );
  },
  async speakingAudio(attemptId: string, anonymousId: string, blob: Blob) {
    const response = await fetch(
      `${BASE}/api/v1/speaking/attempts/${attemptId}/audio?anonymous_id=${encodeURIComponent(anonymousId)}`,
      {
        method: "POST",
        headers: { "content-type": blob.type || "audio/webm", ...csrfHeaders() },
        body: blob,
      },
    );
    if (!response.ok) throw await parseError(response);
    return (await response.json()) as {
      attempt_id: string;
      audio_asset_id: string;
      retention: "saved";
      bytes: number;
    };
  },
  modules() {
    return request<ModuleManifest>("/api/v1/modules");
  },
  languages() {
    return request<LanguageInfo[]>("/api/v1/languages");
  },
  languagePack(tag: string) {
    return request<LanguagePackManifest>(`/api/v1/languages/${encodeURIComponent(tag)}/pack`);
  },
  subtitleRender(sourceId: string, mode: RenderMode = "faithful", layers?: LayerId[]) {
    const params = new URLSearchParams({
      source_module: "listening",
      source_id: sourceId,
      mode,
    });
    if (layers && layers.length > 0) params.set("layers", layers.join(","));
    return request<RenderDocument>(`/api/v1/subtitles/documents/by-source?${params.toString()}`);
  },
  subtitleEvents(payload: {
    session_id: string;
    anonymous_id: string;
    events: { client_event_id: string; event_type: string; payload: Record<string, unknown> }[];
  }) {
    return request<{ accepted: number; duplicates: number; event_ids: string[] }>("/api/v1/subtitles/events", {
      method: "POST",
      body: payload,
      keepalive: true,
    });
  },
};
