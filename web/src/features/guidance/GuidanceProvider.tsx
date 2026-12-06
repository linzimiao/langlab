import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { anonymousId } from "../../core/anonymous";
import { api } from "../../core/api";
import { useLanguage } from "../../core/i18n";
import type {
  GuidanceAnchor,
  GuidanceEventInput,
  GuidanceHint,
  GuidanceHintAction,
  GuidanceLanguage,
  GuidanceLastAttempt,
  GuidanceLearner,
  GuidanceMessage,
  GuidanceModuleId,
  GuidancePanel,
  GuidanceSession,
} from "../../core/types";

export type GuidanceTab = "map" | "explain" | "research";

export interface GuidanceSnapshot {
  moduleId: GuidanceModuleId;
  contentItemId: string;
  anchor?: GuidanceAnchor | null;
  layer?: string | null;
  foldState?: Record<string, unknown>;
  lastAttempt?: GuidanceLastAttempt | null;
  learner?: GuidanceLearner | null;
}

interface GuidanceContextValue {
  session: GuidanceSession | null;
  panel: GuidancePanel | null;
  messages: GuidanceMessage[];
  language: GuidanceLanguage;
  activeTab: GuidanceTab;
  setActiveTab: (tab: GuidanceTab) => void;
  open: boolean;
  setOpen: (open: boolean) => void;
  loading: boolean;
  error: string | null;
  currentHint: GuidanceHint | null;
  hintReason: string | null;
  configure: (snapshot: GuidanceSnapshot) => void;
  retry: () => void;
  explain: (anchor: GuidanceAnchor) => Promise<void>;
  ask: (question: string, anchor?: GuidanceAnchor | null) => Promise<void>;
  evaluateHint: (
    signals: { kind: "replay" | "pause" | "low_score" | "skip"; value: number; at_ms?: number }[],
    anchor?: GuidanceAnchor | null,
  ) => Promise<void>;
  actOnHint: (action: GuidanceHintAction) => Promise<void>;
  rate: (
    target: { messageId?: string | null; hintId?: string | null; entryId?: string | null },
    rating: "useful" | "not_useful",
  ) => Promise<void>;
  changeLanguage: (language: GuidanceLanguage) => Promise<void>;
  setHintsEnabled: (enabled: boolean) => Promise<void>;
  dismissHint: () => void;
  lastFeedback: Record<string, "useful" | "not_useful">;
}

const GuidanceContext = createContext<GuidanceContextValue | null>(null);

function newId(prefix: string): string {
  const random =
    typeof crypto !== "undefined" && "randomUUID" in crypto
      ? crypto.randomUUID().replace(/-/g, "").slice(0, 16)
      : Math.random().toString(36).slice(2, 18);
  return `${prefix}-${random}`;
}

function sameAnchor(left?: GuidanceAnchor | null, right?: GuidanceAnchor | null): boolean {
  if (!left && !right) return true;
  if (!left || !right) return false;
  return (
    (left.id ?? "") === (right.id ?? "") &&
    (left.sentence_id ?? "") === (right.sentence_id ?? "") &&
    (left.ordinal ?? null) === (right.ordinal ?? null) &&
    (left.text ?? "") === (right.text ?? "")
  );
}

export function GuidanceProvider({ children }: { children: ReactNode }) {
  const anon = useMemo(() => anonymousId(), []);
  const { guidanceLanguage } = useLanguage();
  const [session, setSession] = useState<GuidanceSession | null>(null);
  const [panel, setPanel] = useState<GuidancePanel | null>(null);
  const [messages, setMessages] = useState<GuidanceMessage[]>([]);
  const [language, setLanguage] = useState<GuidanceLanguage>(guidanceLanguage);
  const [activeTab, setActiveTabState] = useState<GuidanceTab>("map");
  const [open, setOpenState] = useState(true);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [currentHint, setCurrentHint] = useState<GuidanceHint | null>(null);
  const [hintReason, setHintReason] = useState<string | null>(null);
  const [lastFeedback, setLastFeedback] = useState<Record<string, "useful" | "not_useful">>({});

  const snapshotRef = useRef<GuidanceSnapshot | null>(null);
  const sessionRef = useRef<GuidanceSession | null>(null);
  const panelRef = useRef<GuidancePanel | null>(null);
  const keyRef = useRef<string | null>(null);
  const clientSessionRef = useRef<string | null>(null);
  const languageRef = useRef<GuidanceLanguage>(guidanceLanguage);

  useEffect(() => {
    sessionRef.current = session;
  }, [session]);
  useEffect(() => {
    panelRef.current = panel;
  }, [panel]);
  useEffect(() => {
    languageRef.current = language;
  }, [language]);

  const sendEvent = useCallback(
    (event: Omit<GuidanceEventInput, "client_event_id">) => {
      const active = sessionRef.current;
      if (!active) return;
      const payload = {
        client_event_id: newId("gev"),
        anonymous_id: anon,
        events: [{ ...event, client_event_id: newId("ge") }],
      };
      void api.guidanceEvents(active.id, payload).catch(() => undefined);
    },
    [anon],
  );

  const setActiveTab = useCallback(
    (tab: GuidanceTab) => {
      setActiveTabState(tab);
      sendEvent({ event_type: "tab_view", payload: { tab } });
    },
    [sendEvent],
  );

  const setOpen = useCallback((next: boolean) => {
    setOpenState(next);
  }, []);

  const applyPanel = useCallback((next: GuidancePanel) => {
    setPanel(next);
    panelRef.current = next;
    setSession(next.session);
    sessionRef.current = next.session;
    setMessages(next.messages);
  }, []);

  const loadPanel = useCallback(
    async (activeSession: GuidanceSession) => {
      const next = await api.guidancePanel(activeSession.id);
      applyPanel(next);
    },
    [applyPanel],
  );

  useEffect(() => {
    if (languageRef.current === guidanceLanguage) return;
    setLanguage(guidanceLanguage);
    languageRef.current = guidanceLanguage;
    const active = sessionRef.current;
    if (!active) return;
    void api
      .guidancePatchSession(active.id, { language: guidanceLanguage })
      .then((updated) => {
        setSession(updated);
        sessionRef.current = updated;
        return loadPanel(updated);
      })
      .catch(() => undefined);
  }, [guidanceLanguage, loadPanel]);

  const createSession = useCallback(
    async (snapshot: GuidanceSnapshot) => {
      const key = `${snapshot.moduleId}:${snapshot.contentItemId}`;
      keyRef.current = key;
      clientSessionRef.current = newId("guidance");
      setLoading(true);
      setError(null);
      setCurrentHint(null);
      setHintReason(null);
      try {
        const next = await api.guidanceCreateSession({
          module_id: snapshot.moduleId,
          content_item_id: snapshot.contentItemId,
          anchor: snapshot.anchor ?? null,
          layer: snapshot.layer ?? null,
          fold_state: snapshot.foldState ?? {},
          last_attempt: snapshot.lastAttempt ?? null,
          learner: snapshot.learner ?? null,
          language: languageRef.current,
          client_session_id: clientSessionRef.current,
          anonymous_id: anon,
        });
        applyPanel(next);
      } catch (cause) {
        setError(cause instanceof Error ? cause.message : "引导会话初始化失败");
      } finally {
        setLoading(false);
      }
    },
    [anon, applyPanel],
  );

  const configure = useCallback(
    (snapshot: GuidanceSnapshot) => {
      snapshotRef.current = snapshot;
      const key = `${snapshot.moduleId}:${snapshot.contentItemId}`;
      if (keyRef.current === key) return;
      setPanel(null);
      setMessages([]);
      setSession(null);
      sessionRef.current = null;
      setCurrentHint(null);
      setHintReason(null);
      setOpenState(true);
      void createSession(snapshot);
    },
    [createSession],
  );

  const retry = useCallback(() => {
    const snapshot = snapshotRef.current;
    if (snapshot) void createSession(snapshot);
  }, [createSession]);

  const syncContext = useCallback(
    async (anchorOverride?: GuidanceAnchor | null): Promise<GuidanceSession | null> => {
      const snapshot = snapshotRef.current;
      if (!snapshot) return null;
      if (!sessionRef.current) {
        await createSession(snapshot);
        return sessionRef.current;
      }
      const active = sessionRef.current;
      const ctx = (panelRef.current?.context ?? active.context ?? {}) as Record<string, unknown>;
      const savedAnchor = ctx.anchor as GuidanceAnchor | undefined;
      const anchor = anchorOverride ?? snapshot.anchor ?? null;
      const savedAttempt = ctx.last_attempt as GuidanceLastAttempt | undefined;
      const savedLearner = ctx.learner as GuidanceLearner | undefined;
      const savedFold = JSON.stringify(ctx.fold_state ?? {});
      const nextFold = JSON.stringify(snapshot.foldState ?? {});
      const anchorChanged = !sameAnchor(savedAnchor, anchor);
      const foldChanged = savedFold !== nextFold;
      const layerChanged = (ctx.layer ?? null) !== (snapshot.layer ?? null);
      const attemptChanged =
        (savedAttempt?.attempt_id ?? null) !== (snapshot.lastAttempt?.attempt_id ?? null) ||
        (savedAttempt?.score ?? null) !== (snapshot.lastAttempt?.score ?? null);
      const learnerChanged =
        (savedLearner?.goal ?? null) !== (snapshot.learner?.goal ?? null) ||
        JSON.stringify(savedLearner?.interests ?? []) !== JSON.stringify(snapshot.learner?.interests ?? []);
      if (!(anchorChanged || foldChanged || layerChanged || attemptChanged || learnerChanged)) return active;
      try {
        const updated = await api.guidancePatchSession(active.id, {
          anchor,
          layer: snapshot.layer ?? null,
          fold_state: snapshot.foldState ?? {},
          last_attempt: snapshot.lastAttempt ?? null,
          learner: snapshot.learner ?? null,
        });
        setSession(updated);
        sessionRef.current = updated;
        setPanel((current) => {
          if (!current) return current;
          const next = { ...current, session: updated, context: updated.context };
          panelRef.current = next;
          return next;
        });
        return updated;
      } catch {
        return active;
      }
    },
    [createSession],
  );

  const applyExchange = useCallback(
    (exchange: {
      global_map: GuidancePanel["global_map"];
      explanation: GuidancePanel["explanation"];
      research: GuidancePanel["research"];
      messages: GuidanceMessage[];
      session: GuidanceSession;
    }) => {
      setSession(exchange.session);
      sessionRef.current = exchange.session;
      setPanel((current) => {
        if (!current) return current;
        const next = {
          ...current,
          session: exchange.session,
          global_map: exchange.global_map,
          explanation: exchange.explanation,
          research: exchange.research,
        };
        panelRef.current = next;
        return next;
      });
      setMessages((current) => {
        const seen = new Set(current.map((message) => message.id));
        return [...current, ...exchange.messages.filter((message) => !seen.has(message.id))];
      });
    },
    [],
  );

  const explain = useCallback(
    async (anchor: GuidanceAnchor) => {
      setOpenState(true);
      setActiveTabState("explain");
      const active = await syncContext(anchor);
      if (!active) return;
      try {
        const exchange = await api.guidanceAsk(active.id, {
          client_message_id: newId("msg"),
          intent: "explain",
          anchor,
          language: languageRef.current,
        });
        applyExchange(exchange);
        sendEvent({
          event_type: "anchor_open",
          annotation_id: anchor.annotation_id ?? anchor.id ?? null,
          content_item_id: active.content_item_id,
          knowledge_entry_id: exchange.explanation.knowledge_entry_id,
          confidence: exchange.explanation.confidence,
          payload: { anchor_type: anchor.type, ordinal: anchor.ordinal ?? null },
        });
      } catch (cause) {
        setError(cause instanceof Error ? cause.message : "锚点解释失败");
      }
    },
    [applyExchange, sendEvent, syncContext],
  );

  const ask = useCallback(
    async (question: string, anchor?: GuidanceAnchor | null) => {
      const text = question.trim();
      if (!text) return;
      const active = await syncContext(anchor ?? undefined);
      if (!active) return;
      try {
        const exchange = await api.guidanceAsk(active.id, {
          client_message_id: newId("msg"),
          intent: "ask",
          question: text,
          anchor: anchor ?? null,
          language: languageRef.current,
        });
        applyExchange(exchange);
        setActiveTabState("explain");
        sendEvent({
          event_type: "ask_submit",
          annotation_id: anchor?.annotation_id ?? anchor?.id ?? null,
          content_item_id: active.content_item_id,
          knowledge_entry_id: exchange.explanation.knowledge_entry_id,
          confidence: exchange.explanation.confidence,
          payload: { length: text.length },
        });
      } catch (cause) {
        setError(cause instanceof Error ? cause.message : "提问失败");
      }
    },
    [applyExchange, sendEvent, syncContext],
  );

  const evaluateHint = useCallback(
    async (
      signals: { kind: "replay" | "pause" | "low_score" | "skip"; value: number; at_ms?: number }[],
      anchor?: GuidanceAnchor | null,
    ) => {
      const active = await syncContext(anchor ?? undefined);
      if (!active) return;
      try {
        const result = await api.guidanceEvaluateHint(active.id, {
          client_event_id: newId("hint"),
          signals,
          anchor: anchor ?? null,
          language: languageRef.current,
        });
        if (result.hint && result.reason === "created") {
          setCurrentHint(result.hint);
          setHintReason(result.reason);
        } else if (result.reason === "dismissed" || result.reason === "disabled") {
          setHintReason(result.reason);
        }
      } catch {
        /* proactive hints never block the learning surface */
      }
    },
    [syncContext],
  );

  const actOnHint = useCallback(
    async (action: GuidanceHintAction) => {
      const hint = currentHint;
      if (!hint) return;
      try {
        await api.guidanceHintAction(hint.id, action);
      } catch {
        /* keep the card so the action can be retried */
        return;
      }
      setCurrentHint(null);
      setHintReason(null);
      sendEvent({
        event_type: "hint_action",
        annotation_id: hint.anchor?.id ? String(hint.anchor.id) : null,
        trigger: "proactive",
        knowledge_entry_id: hint.knowledge_entry_id,
        confidence: hint.confidence,
        payload: { action, hint_id: hint.id, kind: hint.kind },
      });
      if (action === "accept") {
        setOpenState(true);
        setActiveTabState("explain");
        const anchor = hint.anchor as unknown as GuidanceAnchor;
        if (anchor?.type) void explain(anchor);
      }
    },
    [currentHint, explain, sendEvent],
  );

  const rate = useCallback(
    async (
      target: { messageId?: string | null; hintId?: string | null; entryId?: string | null },
      rating: "useful" | "not_useful",
    ) => {
      const active = sessionRef.current;
      if (!active) return;
      try {
        await api.guidanceFeedback(active.id, {
          rating,
          message_id: target.messageId ?? null,
          hint_id: target.hintId ?? null,
          knowledge_entry_id: target.entryId ?? null,
        });
      } catch (cause) {
        setError(cause instanceof Error ? cause.message : "反馈提交失败");
        return;
      }
      const key = target.entryId ?? target.messageId ?? target.hintId ?? "explanation";
      setLastFeedback((current) => ({ ...current, [key]: rating }));
    },
    [],
  );

  const changeLanguage = useCallback(
    async (next: GuidanceLanguage) => {
      setLanguage(next);
      languageRef.current = next;
      const active = sessionRef.current;
      if (!active) return;
      try {
        const updated = await api.guidancePatchSession(active.id, { language: next });
        setSession(updated);
        sessionRef.current = updated;
        await loadPanel(updated);
        sendEvent({ event_type: "language_switch", payload: { language: next } });
      } catch (cause) {
        setError(cause instanceof Error ? cause.message : "语言切换失败");
      }
    },
    [loadPanel, sendEvent],
  );

  const dismissHint = useCallback(() => setCurrentHint(null), []);

  const setHintsEnabled = useCallback(async (enabled: boolean) => {
    const active = sessionRef.current;
    if (!active) return;
    try {
      const updated = await api.guidancePatchSession(active.id, { hints_enabled: enabled });
      setSession(updated);
      sessionRef.current = updated;
      setPanel((current) => (current ? { ...current, session: updated } : current));
      if (!enabled) {
        setCurrentHint(null);
        setHintReason("disabled");
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "提示设置保存失败");
    }
  }, []);

  const value = useMemo<GuidanceContextValue>(
    () => ({
      session,
      panel,
      messages,
      language,
      activeTab,
      setActiveTab,
      open,
      setOpen,
      loading,
      error,
      currentHint,
      hintReason,
      configure,
      retry,
      explain,
      ask,
      evaluateHint,
      actOnHint,
      rate,
      changeLanguage,
      setHintsEnabled,
      dismissHint,
      lastFeedback,
    }),
    [
      session,
      panel,
      messages,
      language,
      activeTab,
      setActiveTab,
      open,
      setOpen,
      loading,
      error,
      currentHint,
      hintReason,
      configure,
      retry,
      explain,
      ask,
      evaluateHint,
      actOnHint,
      rate,
      changeLanguage,
      setHintsEnabled,
      dismissHint,
      lastFeedback,
    ],
  );

  return <GuidanceContext.Provider value={value}>{children}</GuidanceContext.Provider>;
}

export function useGuidance(): GuidanceContextValue {
  const value = useContext(GuidanceContext);
  if (!value) throw new Error("useGuidance must be used inside GuidanceProvider");
  return value;
}
