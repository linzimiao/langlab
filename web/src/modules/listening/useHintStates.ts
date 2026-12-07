import { useCallback, useEffect, useMemo, useState } from "react";
import { anonymousId } from "../../core/anonymous";
import { api } from "../../core/api";
import type { HintStateItem, OnboardingModule } from "../../core/types";
import {
  emptyHintLocal,
  readHintLocal,
  writeHintLocal,
  type HintLocalState,
  type HintStateMap,
  type HintStateRecord,
  type ListeningHint,
} from "./hints";

function toRecord(item: HintStateItem): HintStateRecord {
  return {
    status: item.status,
    version: item.version,
    seen_count: item.seen_count,
    cooldown_until: item.cooldown_until,
    updated_at: item.updated_at,
  };
}

function newer(left: HintStateRecord, right: HintStateRecord): HintStateRecord {
  if (!left.updated_at) return right;
  if (!right.updated_at) return left;
  return Date.parse(left.updated_at) >= Date.parse(right.updated_at) ? left : right;
}

export interface HintStateController {
  states: HintStateMap;
  firstVisit: boolean;
  auto: boolean;
  closedAt: string | null;
  markSeen: (hints: ListeningHint[]) => void;
  markDismissed: (hint: ListeningHint) => void;
  markActed: (hint: ListeningHint) => void;
  markFirstSeen: () => void;
  markClosed: () => void;
  setAuto: (enabled: boolean) => void;
}

export function useHintStates(
  moduleId: OnboardingModule,
  contentItemId: string | null,
): HintStateController {
  const anon = useMemo(() => anonymousId(), []);
  const [local, setLocal] = useState<HintLocalState>(() =>
    contentItemId ? readHintLocal(moduleId, contentItemId) : emptyHintLocal(),
  );
  const [firstVisit, setFirstVisit] = useState(() =>
    contentItemId ? !readHintLocal(moduleId, contentItemId).firstSeenAt : true,
  );
  useEffect(() => {
    if (!contentItemId) return;
    const initial = readHintLocal(moduleId, contentItemId);
    setLocal(initial);
    setFirstVisit(!initial.firstSeenAt);
    let cancelled = false;
    api
      .hintStates({ module_id: moduleId, content_item_id: contentItemId, anonymous_id: anon })
      .then((payload) => {
        if (cancelled || payload.items.length === 0) return;
        setLocal((current) => {
          const states: HintStateMap = { ...current.states };
          for (const item of payload.items) {
            const incoming = toRecord(item);
            const existing = states[item.hint_key];
            states[item.hint_key] = existing ? newer(incoming, existing) : incoming;
          }
          const next: HintLocalState = {
            ...current,
            states,
            firstSeenAt: current.firstSeenAt ?? new Date().toISOString(),
          };
          writeHintLocal(moduleId, contentItemId, next);
          return next;
        });
        setFirstVisit(false);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [anon, contentItemId, moduleId]);

  const commit = useCallback(
    (updater: (current: HintLocalState) => HintLocalState) => {
      if (!contentItemId) return;
      setLocal((current) => {
        const next = updater(current);
        writeHintLocal(moduleId, contentItemId, next);
        return next;
      });
    },
    [contentItemId, moduleId],
  );

  const markSeen = useCallback(
    (hints: ListeningHint[]) => {
      if (!contentItemId || hints.length === 0) return;
      const now = new Date();
      const nowIso = now.toISOString();
      commit((current) => {
        const states: HintStateMap = { ...current.states };
        for (const hint of hints) {
          const previous = states[hint.key];
          const seen = previous?.version === hint.version ? previous.seen_count : 0;
          states[hint.key] = {
            status: "seen",
            version: hint.version,
            seen_count: seen + 1,
            cooldown_until: new Date(now.getTime() + hint.cooldownSeconds * 1000).toISOString(),
            updated_at: nowIso,
          };
        }
        return { ...current, states, firstSeenAt: current.firstSeenAt ?? nowIso };
      });
      setFirstVisit(false);
      for (const hint of hints) {
        void api
          .saveHintState({
            module_id: moduleId,
            content_item_id: contentItemId,
            hint_key: hint.key,
            status: "seen",
            version: hint.version,
            cooldown_seconds: hint.cooldownSeconds,
            anonymous_id: anon,
          })
          .catch(() => undefined);
      }
    },
    [anon, commit, contentItemId, moduleId],
  );

  const markDismissed = useCallback(
    (hint: ListeningHint) => {
      if (!contentItemId) return;
      const nowIso = new Date().toISOString();
      commit((current) => ({
        ...current,
        states: {
          ...current.states,
          [hint.key]: {
            status: "dismissed",
            version: hint.version,
            seen_count: current.states[hint.key]?.seen_count ?? 0,
            cooldown_until: null,
            updated_at: nowIso,
          },
        },
      }));
      void api
        .saveHintState({
          module_id: moduleId,
          content_item_id: contentItemId,
          hint_key: hint.key,
          status: "dismissed",
          version: hint.version,
          anonymous_id: anon,
        })
        .catch(() => undefined);
    },
    [anon, commit, contentItemId, moduleId],
  );

  const markActed = useCallback(
    (hint: ListeningHint) => {
      if (!contentItemId) return;
      const nowIso = new Date().toISOString();
      commit((current) => ({
        ...current,
        states: {
          ...current.states,
          [hint.key]: {
            status: "acted",
            version: hint.version,
            seen_count: current.states[hint.key]?.seen_count ?? 0,
            cooldown_until: null,
            updated_at: nowIso,
          },
        },
      }));
      void api
        .saveHintState({
          module_id: moduleId,
          content_item_id: contentItemId,
          hint_key: hint.key,
          status: "acted",
          version: hint.version,
          anonymous_id: anon,
        })
        .catch(() => undefined);
    },
    [anon, commit, contentItemId, moduleId],
  );

  const markFirstSeen = useCallback(() => {
    commit((current) =>
      current.firstSeenAt ? current : { ...current, firstSeenAt: new Date().toISOString() },
    );
    setFirstVisit(false);
  }, [commit]);

  const markClosed = useCallback(() => {
    commit((current) => ({ ...current, closedAt: new Date().toISOString() }));
  }, [commit]);

  const setAuto = useCallback(
    (enabled: boolean) => {
      commit((current) => ({ ...current, auto: enabled }));
    },
    [commit],
  );

  return {
    states: local.states,
    firstVisit,
    auto: local.auto,
    closedAt: local.closedAt,
    markSeen,
    markDismissed,
    markActed,
    markFirstSeen,
    markClosed,
    setAuto,
  };
}
