import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../../core/api";
import { uid } from "../../core/lib";
import type { ClientEvent, EventType, Level, SubtitleMode } from "../../core/types";

interface TrackFields {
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
}

export type PreviewMode = "none" | "full" | "skipped" | "partial";

export function useTracker(anonymousId: string) {
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const sessionRef = useRef<string | null>(null);
  const queueRef = useRef<ClientEvent[]>([]);
  const timerRef = useRef<number | undefined>(undefined);
  const startingRef = useRef<Promise<string | null> | null>(null);
  const flushingRef = useRef(false);

  const flush = useCallback(async () => {
    if (flushingRef.current) return;
    const sid = sessionRef.current;
    if (!sid) return;
    flushingRef.current = true;
    try {
      while (queueRef.current.length > 0 && sessionRef.current) {
        const batch = queueRef.current.slice(0, 50);
        try {
          await api.sendEvents(sessionRef.current, anonymousId, batch);
          queueRef.current = queueRef.current.slice(batch.length);
        } catch {
          queueRef.current = [...batch, ...queueRef.current.slice(batch.length)];
          break;
        }
      }
    } finally {
      flushingRef.current = false;
    }
  }, [anonymousId]);

  const schedule = useCallback(() => {
    if (timerRef.current !== undefined) window.clearTimeout(timerRef.current);
    timerRef.current = window.setTimeout(() => {
      timerRef.current = undefined;
      void flush();
    }, 700);
  }, [flush]);

  const startSession = useCallback(
    (segmentId: string, previewMode: PreviewMode): Promise<string | null> => {
      if (sessionRef.current) return Promise.resolve(sessionRef.current);
      if (startingRef.current) return startingRef.current;
      const agent = typeof navigator === "undefined" ? "unknown" : navigator.userAgent;
      const promise = api
        .createSession({
          segment_id: segmentId,
          anonymous_id: anonymousId,
          preview_mode: previewMode,
          client: {
            agent,
            viewport: `${window.innerWidth}x${window.innerHeight}`,
            app: "langlab-web/0.2",
          },
        })
        .then((session) => {
          sessionRef.current = session.id;
          setSessionId(session.id);
          setError(null);
          void flush();
          return session.id;
        })
        .catch((cause: unknown) => {
          setError(cause instanceof Error ? cause.message : "session unavailable");
          return null;
        })
        .finally(() => {
          startingRef.current = null;
        });
      startingRef.current = promise;
      return promise;
    },
    [anonymousId, flush],
  );

  const track = useCallback(
    (eventType: EventType, fields: TrackFields = {}) => {
      const event: ClientEvent = {
        client_event_id: uid(),
        event_type: eventType,
        client_ts: new Date().toISOString(),
        ...fields,
      };
      queueRef.current.push(event);
      schedule();
    },
    [schedule],
  );

  const finish = useCallback(
    (summary: Record<string, unknown>) => {
      const sid = sessionRef.current;
      if (!sid) return;
      sessionRef.current = null;
      setSessionId(null);
      if (timerRef.current !== undefined) window.clearTimeout(timerRef.current);
      const pending = queueRef.current.splice(0);
      const event: ClientEvent = {
        client_event_id: uid(),
        event_type: "session_end",
        client_ts: new Date().toISOString(),
        payload: summary,
      };
      const tail = [...pending, event];
      for (let index = 0; index < tail.length; index += 100) {
        void api.sendEvents(sid, anonymousId, tail.slice(index, index + 100), true).catch(() => undefined);
      }
    },
    [anonymousId],
  );

  useEffect(
    () => () => {
      if (timerRef.current !== undefined) window.clearTimeout(timerRef.current);
    },
    [],
  );

  return { sessionId, error, startSession, track, finish };
}
