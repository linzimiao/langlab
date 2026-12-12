import { useCallback, useEffect, useState } from "react";
import { anonymousId } from "./anonymous";
import { api } from "./api";
import type { ResearchFlag, ResearchFlags } from "./types";
import { uuid } from "./lib";

export type FlagSource = ResearchFlag["source"] | "env";
export type FlagSurface = "speaking.practice" | "research.consent";

export interface ResolvedFlag {
  enabled: boolean;
  variant: string;
  source: FlagSource;
  loading: boolean;
}

export function envSpeakingReverse(): boolean {
  return (import.meta.env.VITE_SPEAKING_REVERSE ?? "true") !== "false";
}

export function resolveFlag(
  payload: ResearchFlags | null,
  key: string,
  fallback: { enabled: boolean; variant?: string },
): ResolvedFlag {
  const flag = payload?.flags?.[key];
  if (!flag) {
    return {
      enabled: fallback.enabled,
      variant: fallback.variant ?? "control",
      source: "env",
      loading: false,
    };
  }
  return {
    enabled: flag.enabled,
    variant: flag.variant,
    source: flag.source,
    loading: false,
  };
}

export function useFeatureFlag(
  key: string,
  fallback: { enabled: boolean; variant?: string },
): ResolvedFlag & {
  recordExposure: (surface: FlagSurface, metadata?: Record<string, unknown>) => void;
} {
  const [anonymous] = useState(() => anonymousId());
  const [resolved, setResolved] = useState<ResolvedFlag>({
    enabled: fallback.enabled,
    variant: fallback.variant ?? "control",
    source: "env",
    loading: true,
  });

  useEffect(() => {
    let cancelled = false;
    api
      .researchFlags(anonymous)
      .then((payload) => {
        if (!cancelled) setResolved(resolveFlag(payload, key, fallback));
      })
      .catch(() => {
        if (!cancelled) {
          setResolved({
            enabled: fallback.enabled,
            variant: fallback.variant ?? "control",
            source: "env",
            loading: false,
          });
        }
      });
    return () => {
      cancelled = true;
    };
    // The fallback object is intentionally compared by its scalar fields.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [anonymous, key, fallback.enabled, fallback.variant]);

  const recordExposure = useCallback(
    (surface: FlagSurface, metadata: Record<string, unknown> = {}) => {
      void api
        .researchExposure({
          flag_key: key,
          anonymous_id: anonymous,
          surface,
          client_event_id: uuid(),
          metadata,
        })
        .catch(() => undefined);
    },
    [anonymous, key],
  );

  return { ...resolved, recordExposure };
}
