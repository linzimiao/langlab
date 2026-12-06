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
  SpeakingPrompt,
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

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    method: options.method ?? "GET",
    headers: options.body === undefined ? undefined : { "content-type": "application/json" },
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
    keepalive: options.keepalive,
  });
  if (!response.ok) {
    let code = `http_${response.status}`;
    let message = response.statusText || "request failed";
    try {
      const payload = await response.json();
      code = payload?.error?.code ?? code;
      message = payload?.error?.message ?? message;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(response.status, code, message);
  }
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
