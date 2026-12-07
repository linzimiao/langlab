import { useCallback, useEffect, useMemo, useState } from "react";
import { anonymousId } from "../../core/anonymous";
import { api } from "../../core/api";
import type { OnboardingModule } from "../../core/types";

const GUIDE_VERSION = "v1";
const SEEN_STATUSES = new Set(["completed", "skipped"]);

function cacheKey(moduleId: OnboardingModule, contentItemId: string): string {
  return `langlab.onboarding.${GUIDE_VERSION}.${moduleId}.${contentItemId}`;
}

function readCache(moduleId: OnboardingModule, contentItemId: string): string | null {
  try {
    return window.localStorage.getItem(cacheKey(moduleId, contentItemId));
  } catch {
    return null;
  }
}

function writeCache(moduleId: OnboardingModule, contentItemId: string, status: string): void {
  try {
    window.localStorage.setItem(cacheKey(moduleId, contentItemId), status);
  } catch {
    /* storage may be unavailable in private mode */
  }
}

export type OnboardingPhase = "loading" | "fresh" | "seen" | "error";

export interface OnboardingController {
  phase: OnboardingPhase;
  visible: boolean;
  pending: boolean;
  complete: () => Promise<void>;
  skip: () => Promise<void>;
  replay: () => void;
}

/**
 * Show the shared study guide once per owner + module + content item.
 *
 * The server row is authoritative; localStorage only prevents a flash while
 * the state request is in flight. A failed request stays silent instead of
 * interrupting the learning surface with a modal that cannot be saved.
 */
export function useOnboarding(
  moduleId: OnboardingModule,
  contentItemId: string | null,
): OnboardingController {
  const anon = useMemo(() => anonymousId(), []);
  const [phase, setPhase] = useState<OnboardingPhase>("loading");
  const [visible, setVisible] = useState(false);
  const [pending, setPending] = useState(false);

  useEffect(() => {
    if (!contentItemId) {
      setPhase("loading");
      setVisible(false);
      return;
    }
    let cancelled = false;
    const cached = readCache(moduleId, contentItemId);
    setPhase(cached && SEEN_STATUSES.has(cached) ? "seen" : "loading");
    setVisible(false);
    setPending(false);

    api
      .onboardingState({
        module_id: moduleId,
        content_item_id: contentItemId,
        anonymous_id: anon,
      })
      .then((state) => {
        if (cancelled) return;
        if (state.status && SEEN_STATUSES.has(state.status)) {
          writeCache(moduleId, contentItemId, state.status);
          setPhase("seen");
          setVisible(false);
          return;
        }
        if (cached && SEEN_STATUSES.has(cached)) {
          setPhase("seen");
          return;
        }
        setPhase("fresh");
        setVisible(true);
      })
      .catch(() => {
        if (cancelled) return;
        setPhase("error");
        setVisible(false);
      });

    return () => {
      cancelled = true;
    };
  }, [anon, contentItemId, moduleId]);

  const replay = useCallback(() => {
    if (!contentItemId) return;
    setVisible(true);
    setPhase("fresh");
  }, [contentItemId]);

  useEffect(() => {
    const onReplay = () => replay();
    window.addEventListener("langlab:replay-onboarding", onReplay);
    return () => window.removeEventListener("langlab:replay-onboarding", onReplay);
  }, [replay]);

  const persist = useCallback(
    async (status: "completed" | "skipped") => {
      if (!contentItemId) return;
      setPending(true);
      setVisible(false);
      setPhase("seen");
      writeCache(moduleId, contentItemId, status);
      try {
        await api.saveOnboardingState({
          module_id: moduleId,
          content_item_id: contentItemId,
          status,
          anonymous_id: anon,
          version: GUIDE_VERSION,
        });
      } catch {
        /* local cache still prevents repetition; retry happens on next action */
      } finally {
        setPending(false);
      }
    },
    [anon, contentItemId, moduleId],
  );

  const complete = useCallback(() => persist("completed"), [persist]);
  const skip = useCallback(() => persist("skipped"), [persist]);

  return { phase, visible, pending, complete, skip, replay };
}
