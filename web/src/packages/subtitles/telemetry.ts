import { useCallback, useEffect, useRef, useState } from "react";

export type SubtitleEventType =
  | "subtitle_fold"
  | "subtitle_layer"
  | "subtitle_anchor_click"
  | "subtitle_mode";

export interface EventResearchFields {
  schema_version?: string;
  experiment_id?: string | null;
  variant?: string | null;
  content_item_id?: string | null;
  annotation_id?: string | null;
  model_version?: string | null;
}

export interface SubtitleEvent extends EventResearchFields {
  client_event_id: string;
  event_type: SubtitleEventType;
  schema_version: string;
  payload: Record<string, unknown>;
}

const BASE = (import.meta.env.VITE_API_BASE ?? "").replace(/\/$/, "");

export function makeEventId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  return `sub-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

export function makeSessionId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  return "00000000-0000-4000-8000-000000000000";
}

async function postEvents(
  sessionId: string,
  anonymousId: string,
  events: SubtitleEvent[],
  keepalive = false,
): Promise<void> {
  if (events.length === 0) return;
  await fetch(`${BASE}/api/v1/subtitles/events`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ session_id: sessionId, anonymous_id: anonymousId, events }),
    keepalive,
  });
}

/**
 * Batched, anonymous-first subtitle interaction telemetry. Events are stored in
 * the platform ledger under module_id=subtitles with client_event_id
 * idempotency, so retries after a failed flush are safe.
 */
export function useSubtitleTelemetry(anonymousId: string, sessionId: string | null) {
  const [fallbackSession] = useState(makeSessionId);
  const [error, setError] = useState<string | null>(null);
  const sessionRef = useRef<string>(sessionId ?? fallbackSession);
  const queueRef = useRef<SubtitleEvent[]>([]);
  const timerRef = useRef<number | undefined>(undefined);
  const flushingRef = useRef(false);
  sessionRef.current = sessionId ?? fallbackSession;

  const flush = useCallback(
    async (keepalive = false) => {
      if (flushingRef.current || queueRef.current.length === 0) return;
      flushingRef.current = true;
      try {
        while (queueRef.current.length > 0) {
          const batch = queueRef.current.slice(0, 100);
          try {
            await postEvents(sessionRef.current, anonymousId, batch, keepalive);
            queueRef.current = queueRef.current.slice(batch.length);
          } catch (cause) {
            setError(cause instanceof Error ? cause.message : "subtitle telemetry unavailable");
            break;
          }
        }
      } finally {
        flushingRef.current = false;
      }
    },
    [anonymousId],
  );

  const track = useCallback(
    (eventType: SubtitleEventType, payload: Record<string, unknown> = {}, research: EventResearchFields = {}) => {
      queueRef.current.push({
        client_event_id: makeEventId(),
        event_type: eventType,
        schema_version: research.schema_version ?? "1.0",
        experiment_id: research.experiment_id ?? null,
        variant: research.variant ?? null,
        content_item_id: research.content_item_id ?? null,
        annotation_id: research.annotation_id ?? null,
        model_version: research.model_version ?? null,
        payload: { ...payload, client_ts: new Date().toISOString() },
      });
      if (timerRef.current !== undefined) window.clearTimeout(timerRef.current);
      timerRef.current = window.setTimeout(() => {
        timerRef.current = undefined;
        void flush();
      }, 650);
    },
    [flush],
  );

  useEffect(() => {
    const onPageHide = () => {
      void flush(true);
    };
    window.addEventListener("pagehide", onPageHide);
    return () => {
      window.removeEventListener("pagehide", onPageHide);
      if (timerRef.current !== undefined) window.clearTimeout(timerRef.current);
      void flush(true);
    };
  }, [flush]);

  return { track, flush, error };
}
