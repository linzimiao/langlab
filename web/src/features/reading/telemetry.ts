import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../../core/api";
import type { ReadingEventInput, ReadingEventType } from "../../core/types";
import { makeEventId, makeSessionId } from "../../packages/subtitles/telemetry";

interface TrackFields {
  layer?: ReadingEventInput["layer"];
  annotation_id?: string | null;
  fold_group_id?: string | null;
  sentence_id?: string | null;
  token_id?: string | null;
  position_ms?: number | null;
  start_ms?: number | null;
  end_ms?: number | null;
  payload?: Record<string, unknown>;
}

/**
 * Batched reading telemetry. Every event carries module_id=reading server-side;
 * the client adds document_id as content_item_id and annotation ids per event.
 */
export function useReadingTelemetry(documentId: string | null, anonymousId: string) {
  const [sessionId] = useState(makeSessionId);
  const [error, setError] = useState<string | null>(null);
  const queueRef = useRef<ReadingEventInput[]>([]);
  const timerRef = useRef<number | undefined>(undefined);
  const flushingRef = useRef(false);
  const documentRef = useRef<string | null>(documentId);
  documentRef.current = documentId;

  const flush = useCallback(
    async () => {
      if (flushingRef.current || queueRef.current.length === 0) return;
      const activeDocument = documentRef.current;
      if (!activeDocument) return;
      flushingRef.current = true;
      try {
        while (queueRef.current.length > 0) {
          const batch = queueRef.current.slice(0, 100);
          try {
            await api.readingEvents(activeDocument, sessionId, anonymousId, batch);
            queueRef.current = queueRef.current.slice(batch.length);
          } catch (cause) {
            setError(cause instanceof Error ? cause.message : "阅读事件暂不可用");
            break;
          }
        }
      } finally {
        flushingRef.current = false;
      }
    },
    [anonymousId, sessionId],
  );

  const track = useCallback(
    (eventType: ReadingEventType, fields: TrackFields = {}) => {
      const document = documentRef.current;
      if (!document) return;
      queueRef.current.push({
        client_event_id: makeEventId(),
        event_type: eventType,
        content_item_id: document,
        layer: fields.layer ?? null,
        annotation_id: fields.annotation_id ?? null,
        fold_group_id: fields.fold_group_id ?? null,
        sentence_id: fields.sentence_id ?? null,
        token_id: fields.token_id ?? null,
        position_ms: fields.position_ms ?? null,
        start_ms: fields.start_ms ?? null,
        end_ms: fields.end_ms ?? null,
        payload: {
          ...fields.payload,
          client_ts: new Date().toISOString(),
          surface: "reading",
        },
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
      void flush();
    };
    window.addEventListener("pagehide", onPageHide);
    return () => {
      window.removeEventListener("pagehide", onPageHide);
      if (timerRef.current !== undefined) window.clearTimeout(timerRef.current);
      void flush();
    };
  }, [flush]);

  return { track, flush, error, sessionId };
}
