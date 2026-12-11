import type { ModuleManifest } from "./modules/types";
import type { LayerId, RenderDocument, RenderMode } from "../packages/subtitles/types";
import type {
  AlignmentUnit,
  AssessmentAdapter,
  Capability,
  ClientEvent,
  Domain,
  GuidanceAnchor,
  GuidanceEventInput,
  GuidanceExchange,
  GuidanceFeedbackResult,
  GuidanceHint,
  GuidanceHintAction,
  GuidanceHintEvaluate,
  GuidanceKnowledgeEntry,
  GuidanceKnowledgeList,
  GuidanceLanguage,
  GuidanceMessage,
  GuidancePanel,
  GuidanceSession,
  GuidanceSessionCreate,
  GuidanceSessionPatch,
  HintStateItem,
  HintStateList,
  LanguageContent,
  LanguageContentType,
  LanguageInfo,
  LanguagePackDetail,
  LanguagePackManifest,
  LanguageRegistry,
  LanguageSettings,
  LanguageSettingsUpdate,
  LanguageSwitchInput,
  ListeningSession,
  OnboardingModule,
  OnboardingState,
  PlayerData,
  ReadingComparison,
  ReadingCorrection,
  ReadingDocumentDetail,
  ReadingDocumentSummary,
  ReadingEventBatchResult,
  ReadingEventInput,
  ReadingFoldGroup,
  ReadingLayer,
  ReadingParaphrase,
  ReadingPassage,
  ResearchConsent,
  ResearchExposure,
  ResearchFlags,
  ResearchMetric,
  ResearchOverview,
  ResearchQualityReport,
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
  UiResolve,
  WritingDifficulty,
  WritingDraftSaveResult,
  WritingEvaluateResult,
  WritingEventInput,
  WritingGenre,
  WritingItemUsageResult,
  WritingLearnedItemList,
  WritingPanel,
  WritingPrompt,
  WritingPromptGeneratePayload,
  WritingSession,
  WritingSessionCreatePayload,
  WritingSourceModule,
  WritingUsageList,
  WritingFeedback,
} from "./types";
import { uuid } from "./lib";

const BASE = (import.meta.env.VITE_API_BASE ?? "").replace(/\/$/, "");

export type ReadingRender = RenderDocument & {
  layer: ReadingLayer;
  generation_version: string;
  corrections_applied: number;
};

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
  guidanceKnowledge(params: {
    q?: string;
    type?: string;
    language?: GuidanceLanguage;
    limit?: number;
  } = {}) {
    const query = new URLSearchParams();
    if (params.q) query.set("q", params.q);
    if (params.type) query.set("type", params.type);
    query.set("language", params.language ?? "zh");
    query.set("limit", String(params.limit ?? 100));
    return request<GuidanceKnowledgeList>(`/api/v1/guidance/knowledge?${query.toString()}`);
  },
  guidanceEntry(entryId: string, language: GuidanceLanguage = "zh") {
    return request<GuidanceKnowledgeEntry>(
      `/api/v1/guidance/knowledge/${entryId}?language=${language}`,
    );
  },
  guidanceCreateSession(payload: GuidanceSessionCreate) {
    return request<GuidancePanel>("/api/v1/guidance/sessions", {
      method: "POST",
      body: payload,
    });
  },
  guidancePanel(sessionId: string) {
    return request<GuidancePanel>(`/api/v1/guidance/sessions/${sessionId}`);
  },
  guidancePatchSession(sessionId: string, payload: GuidanceSessionPatch) {
    return request<GuidanceSession>(`/api/v1/guidance/sessions/${sessionId}`, {
      method: "PATCH",
      body: payload,
    });
  },
  guidanceMessages(sessionId: string) {
    return request<GuidanceMessage[]>(`/api/v1/guidance/sessions/${sessionId}/messages`);
  },
  guidanceAsk(
    sessionId: string,
    payload: {
      client_message_id: string;
      intent: "ask" | "map" | "explain" | "research";
      question?: string;
      anchor?: GuidanceAnchor | null;
      language?: GuidanceLanguage;
    },
  ) {
    return request<GuidanceExchange>(`/api/v1/guidance/sessions/${sessionId}/messages`, {
      method: "POST",
      body: payload,
    });
  },
  guidanceHints(sessionId: string) {
    return request<{ items: GuidanceHint[] }>(`/api/v1/guidance/sessions/${sessionId}/hints`);
  },
  guidanceEvaluateHint(
    sessionId: string,
    payload: {
      client_event_id: string;
      signals: { kind: "replay" | "pause" | "low_score" | "skip"; value: number; at_ms?: number }[];
      anchor?: GuidanceAnchor | null;
      language?: GuidanceLanguage;
    },
  ) {
    return request<GuidanceHintEvaluate>(
      `/api/v1/guidance/sessions/${sessionId}/hints/evaluate`,
      { method: "POST", body: payload },
    );
  },
  guidanceHintAction(hintId: string, action: GuidanceHintAction) {
    return request<GuidanceHint>(`/api/v1/guidance/hints/${hintId}`, {
      method: "PATCH",
      body: { action },
    });
  },
  guidanceFeedback(
    sessionId: string,
    payload: {
      rating: "useful" | "not_useful";
      message_id?: string | null;
      hint_id?: string | null;
      knowledge_entry_id?: string | null;
      reason?: string | null;
    },
  ) {
    return request<GuidanceFeedbackResult>(`/api/v1/guidance/sessions/${sessionId}/feedback`, {
      method: "POST",
      body: payload,
    });
  },
  guidanceEvents(
    sessionId: string,
    payload: {
      client_event_id: string;
      anonymous_id?: string;
      events: GuidanceEventInput[];
    },
  ) {
    return request<{ accepted: number; duplicates: number; event_ids: string[] }>(
      `/api/v1/guidance/sessions/${sessionId}/events`,
      { method: "POST", body: payload, keepalive: true },
    );
  },
  segments(language?: string) {
    const query = language ? `?language=${encodeURIComponent(language)}` : "";
    return request<SegmentListItem[]>(`/api/v1/listening/segments${query}`);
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
  readingDocuments(language?: string) {
    const query = language ? `?language=${encodeURIComponent(language)}` : "";
    return request<ReadingDocumentSummary[]>(`/api/v1/reading/documents${query}`);
  },
  readingDocument(documentId: string) {
    return request<ReadingDocumentDetail>(`/api/v1/reading/documents/${documentId}`);
  },
  readingRender(documentId: string, layer: ReadingLayer) {
    return request<ReadingRender>(
      `/api/v1/reading/documents/${documentId}/render?layer=${layer}`,
    );
  },
  readingFoldGroups(documentId: string) {
    return request<ReadingFoldGroup[]>(`/api/v1/reading/documents/${documentId}/fold-groups`);
  },
  readingParaphrases(documentId: string) {
    return request<ReadingParaphrase[]>(`/api/v1/reading/documents/${documentId}/paraphrases`);
  },
  readingComparison(documentId: string) {
    return request<ReadingComparison>(`/api/v1/reading/documents/${documentId}/comparison`);
  },
  readingCorrection(
    documentId: string,
    payload: {
      layer: ReadingLayer | "all";
      target_type: "token" | "sentence" | "fold_group" | "paraphrase";
      target_id: string;
      field?: string;
      old_value?: string | null;
      new_value: string;
      note?: string | null;
    },
  ) {
    return request<ReadingCorrection>(
      `/api/v1/reading/documents/${documentId}/corrections`,
      { method: "PATCH", body: payload },
    );
  },
  readingEvents(
    documentId: string,
    sessionId: string,
    anonymousId: string,
    events: ReadingEventInput[],
  ) {
    return request<ReadingEventBatchResult>(
      `/api/v1/reading/documents/${documentId}/events`,
      {
        method: "POST",
        body: { session_id: sessionId, anonymous_id: anonymousId, events },
        keepalive: true,
      },
    );
  },
  writingPrompts(
    params: {
      genre?: WritingGenre;
      difficulty?: WritingDifficulty;
      limit?: number;
      language?: string;
    } = {},
  ) {
    const query = new URLSearchParams();
    if (params.genre) query.set("genre", params.genre);
    if (params.difficulty) query.set("difficulty", params.difficulty);
    if (params.language) query.set("language", params.language);
    query.set("limit", String(params.limit ?? 100));
    return request<WritingPrompt[]>(`/api/v1/writing/prompts?${query.toString()}`);
  },
  writingGeneratePrompt(payload: WritingPromptGeneratePayload) {
    return request<WritingPrompt>("/api/v1/writing/prompts/generate", {
      method: "POST",
      body: payload,
    });
  },
  writingItems(
    params: { module?: WritingSourceModule | "all"; q?: string; limit?: number } = {},
  ) {
    const query = new URLSearchParams();
    if (params.module && params.module !== "all") query.set("module", params.module);
    if (params.q) query.set("q", params.q);
    query.set("limit", String(params.limit ?? 120));
    return request<WritingLearnedItemList>(`/api/v1/writing/items?${query.toString()}`);
  },
  writingCreateSession(payload: WritingSessionCreatePayload) {
    return request<WritingPanel>("/api/v1/writing/sessions", {
      method: "POST",
      body: payload,
    });
  },
  writingSession(sessionId: string) {
    return request<WritingPanel>(`/api/v1/writing/sessions/${sessionId}`);
  },
  writingPatchSession(
    sessionId: string,
    payload: { status?: "active" | "completed" | "abandoned" },
  ) {
    return request<WritingSession>(`/api/v1/writing/sessions/${sessionId}`, {
      method: "PATCH",
      body: payload,
    });
  },
  writingSaveDraft(sessionId: string, content: string, note?: string) {
    return request<WritingDraftSaveResult>(`/api/v1/writing/sessions/${sessionId}/draft`, {
      method: "PUT",
      body: { content, note: note ?? null },
    });
  },
  writingEvaluate(sessionId: string) {
    return request<WritingEvaluateResult>(`/api/v1/writing/sessions/${sessionId}/evaluate`, {
      method: "POST",
      body: {},
    });
  },
  writingRecordItem(
    sessionId: string,
    item: {
      source_module: WritingSourceModule;
      content_item_id: string;
      anchor_id: string;
      item_type: "word" | "chunk" | "sentence";
      text: string;
      normalized?: string;
      metadata?: Record<string, unknown>;
    },
  ) {
    return request<WritingItemUsageResult>(`/api/v1/writing/sessions/${sessionId}/items`, {
      method: "POST",
      body: item,
    });
  },
  writingUsage(sessionId: string) {
    return request<WritingUsageList>(`/api/v1/writing/sessions/${sessionId}/items`);
  },
  writingPatchFeedback(feedbackId: string, action: "accept" | "dismiss") {
    return request<WritingFeedback>(`/api/v1/writing/feedback/${feedbackId}`, {
      method: "PATCH",
      body: { action },
    });
  },
  writingEvents(
    sessionId: string,
    events: WritingEventInput[],
    anonymousId?: string,
  ) {
    return request<{ accepted: number; duplicates: number; event_ids: string[] }>(
      `/api/v1/writing/sessions/${sessionId}/events`,
      {
        method: "POST",
        body: {
          anonymous_id: anonymousId,
          events: events.map((event) => ({
            ...event,
            client_event_id: event.client_event_id ?? uuid(),
          })),
        },
      },
    );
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
  researchConsent(anonymousId: string) {
    return request<ResearchConsent>(
      `/api/v1/research/consent?anonymous_id=${encodeURIComponent(anonymousId)}`,
    );
  },
  researchConsentUpdate(payload: {
    action: "opt_in" | "opt_out" | "withdraw" | "retention_update";
    anonymous_id: string;
    client_event_id: string;
    data_uses?: string[];
    retention_days?: number;
    policy_version?: string;
    contact_email?: string;
    source?: "consent_center" | "api" | "import";
  }) {
    return request<ResearchConsent>("/api/v1/research/consent", {
      method: "POST",
      body: payload,
    });
  },
  researchFlags(anonymousId: string) {
    return request<ResearchFlags>(
      `/api/v1/research/flags?anonymous_id=${encodeURIComponent(anonymousId)}`,
    );
  },
  researchExposure(payload: {
    flag_key: string;
    anonymous_id: string;
    surface: string;
    client_event_id: string;
    metadata?: Record<string, unknown>;
  }) {
    return request<ResearchExposure>("/api/v1/research/exposures", {
      method: "POST",
      body: payload,
      keepalive: true,
    });
  },
  researchMetrics() {
    return request<ResearchMetric[]>("/api/v1/research/metrics");
  },
  researchOverview(days = 7) {
    return request<ResearchOverview>(`/api/v1/research/admin/overview?days=${days}`);
  },
  researchQuality(days = 7) {
    return request<ResearchQualityReport>(`/api/v1/research/admin/quality?days=${days}`);
  },
  researchRunQuality(day: string) {
    return request<ResearchQualityReport>("/api/v1/research/admin/quality/run", {
      method: "POST",
      body: { day },
    });
  },
  languages() {
    return request<LanguageInfo[]>("/api/v1/languages");
  },
  languagePack(tag: string) {
    return request<LanguagePackManifest>(`/api/v1/languages/${encodeURIComponent(tag)}/pack`);
  },
  languageRegistry() {
    return request<LanguageRegistry>("/api/v1/language/registry");
  },
  languagePackDetail(code: string, baseLanguage?: string) {
    const query = baseLanguage ? `?base_language=${encodeURIComponent(baseLanguage)}` : "";
    return request<LanguagePackDetail>(
      `/api/v1/language/packs/${encodeURIComponent(code)}${query}`,
    );
  },
  languageUi(params: { language: string; base_language?: string; keys?: string[] }) {
    const query = new URLSearchParams({ language: params.language });
    if (params.base_language) query.set("base_language", params.base_language);
    if (params.keys && params.keys.length > 0) query.set("keys", params.keys.join(","));
    return request<UiResolve>(`/api/v1/language/ui?${query.toString()}`);
  },
  languageSettings(anonymousId?: string) {
    const query = anonymousId ? `?anonymous_id=${encodeURIComponent(anonymousId)}` : "";
    return request<LanguageSettings>(`/api/v1/language/settings${query}`);
  },
  languageUpdateSettings(payload: LanguageSettingsUpdate) {
    return request<LanguageSettings>("/api/v1/language/settings", {
      method: "PUT",
      body: payload,
    });
  },
  languageSwitch(payload: LanguageSwitchInput) {
    return request<LanguageSettings>("/api/v1/language/switch", {
      method: "POST",
      body: payload,
    });
  },
  languageContent(
    params: { language: string; content_type?: LanguageContentType; limit?: number } = {
      language: "en",
    },
  ) {
    const query = new URLSearchParams({ language: params.language });
    if (params.content_type) query.set("content_type", params.content_type);
    query.set("limit", String(params.limit ?? 50));
    return request<LanguageContent>(`/api/v1/language/content?${query.toString()}`);
  },
  languageAdapters(language?: string) {
    const query = language ? `?language=${encodeURIComponent(language)}` : "";
    return request<AssessmentAdapter[]>(`/api/v1/language/adapters${query}`);
  },
  languageMissingKey(payload: {
    key: string;
    language: string;
    base_language?: string;
    surface?: string;
    anonymous_id?: string;
    client_event_id?: string;
  }) {
    return request<{ recorded: boolean; key: string; language: string }>(
      "/api/v1/language/ui/missing",
      { method: "POST", body: payload },
    );
  },
  onboardingState(params: {
    module_id: OnboardingModule;
    content_item_id: string;
    anonymous_id?: string;
  }) {
    const query = new URLSearchParams({
      module_id: params.module_id,
      content_item_id: params.content_item_id,
    });
    if (params.anonymous_id) query.set("anonymous_id", params.anonymous_id);
    return request<OnboardingState>(`/api/v1/onboarding/state?${query.toString()}`);
  },
  saveOnboardingState(payload: {
    module_id: OnboardingModule;
    content_item_id: string;
    status: "completed" | "skipped";
    anonymous_id?: string;
    version?: string;
  }) {
    return request<OnboardingState>("/api/v1/onboarding/state", {
      method: "PUT",
      body: payload,
    });
  },
  hintStates(params: {
    module_id: OnboardingModule;
    content_item_id: string;
    anonymous_id?: string;
  }) {
    const query = new URLSearchParams({
      module_id: params.module_id,
      content_item_id: params.content_item_id,
    });
    if (params.anonymous_id) query.set("anonymous_id", params.anonymous_id);
    return request<HintStateList>(`/api/v1/hints/state?${query.toString()}`);
  },
  saveHintState(payload: {
    module_id: OnboardingModule;
    content_item_id: string;
    hint_key: string;
    status: "seen" | "dismissed" | "acted";
    anonymous_id?: string;
    version?: string;
    cooldown_seconds?: number;
  }) {
    return request<HintStateItem>("/api/v1/hints/state", {
      method: "PUT",
      body: payload,
    });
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
