import { describe, expect, it } from "vitest";
import {
  PRACTICE_STEPS,
  listeningHints,
  selectHints,
  type HintStateMap,
  type ListeningHintSnapshot,
} from "./hints";

const base: ListeningHintSnapshot = {
  ready: true,
  replayCount: 0,
  replayText: null,
  quizAnswered: 0,
  quizCorrect: 0,
  stalled: false,
  error: null,
};

function record(
  overrides: Partial<HintStateMap[string]> = {},
): HintStateMap[string] {
  return {
    status: "seen",
    version: "v1",
    seen_count: 1,
    cooldown_until: null,
    updated_at: new Date().toISOString(),
    ...overrides,
  };
}

describe("contextual listening hints", () => {
  it("prioritises error, low score and repeated replay, capped at three", () => {
    const snapshot: ListeningHintSnapshot = {
      ...base,
      error: "媒体文件未找到",
      quizAnswered: 2,
      quizCorrect: 0,
      replayCount: 4,
      replayText: "gonna",
      stalled: true,
    };
    const hints = listeningHints(snapshot);
    expect(hints.slice(0, 3).map((hint) => hint.key)).toEqual([
      "media_error",
      "low_quiz_score",
      "replay_three_times",
    ]);
    expect(selectHints(snapshot, {}, true)).toHaveLength(3);
  });

  it("shows the first-visit card only for a first visit", () => {
    expect(selectHints(base, {}, true).map((hint) => hint.key)).toEqual(["first_visit"]);
    expect(selectHints(base, {}, false)).toEqual([]);
  });

  it("honours cooldown, dismissal and the seen-count cap", () => {
    const future = new Date(Date.now() + 60_000).toISOString();
    const cooling = { first_visit: record({ cooldown_until: future }) };
    expect(selectHints(base, cooling, true)).toEqual([]);

    const dismissed = { first_visit: record({ status: "dismissed" }) };
    expect(selectHints(base, dismissed, true)).toEqual([]);

    const repeated = { first_visit: record({ seen_count: 3 }) };
    expect(selectHints(base, repeated, true)).toEqual([]);

    const expired = {
      first_visit: record({ cooldown_until: new Date(Date.now() - 60_000).toISOString() }),
    };
    expect(selectHints(base, expired, true).map((hint) => hint.key)).toEqual(["first_visit"]);
  });

  it("suppresses an acted hint for a day, then allows a new version", () => {
    const acted = {
      first_visit: record({ status: "acted", updated_at: new Date().toISOString() }),
    };
    expect(selectHints(base, acted, true)).toEqual([]);

    const actedTwoHoursAgo = {
      first_visit: record({
        status: "acted",
        updated_at: new Date(Date.now() - 2 * 60 * 60 * 1000).toISOString(),
      }),
    };
    expect(selectHints(base, actedTwoHoursAgo, true)).toEqual([]);

    const old = {
      first_visit: record({
        status: "acted",
        updated_at: new Date(Date.now() - 48 * 60 * 60 * 1000).toISOString(),
      }),
    };
    expect(selectHints(base, old, true).map((hint) => hint.key)).toEqual(["first_visit"]);

    const bumped = {
      first_visit: record({ status: "dismissed", version: "v0" }),
    };
    expect(selectHints(base, bumped, true).map((hint) => hint.key)).toEqual(["first_visit"]);
  });

  it("keeps cooldowns in the API-supported seconds range", () => {
    const snapshot: ListeningHintSnapshot = {
      ...base,
      error: "media",
      quizAnswered: 2,
      quizCorrect: 0,
      replayCount: 3,
      stalled: true,
    };
    for (const hint of [...listeningHints(snapshot), ...PRACTICE_STEPS]) {
      expect(Number.isInteger(hint.cooldownSeconds)).toBe(true);
      expect(hint.cooldownSeconds).toBeGreaterThanOrEqual(0);
      expect(hint.cooldownSeconds).toBeLessThanOrEqual(86_400);
    }
  });

  it("keeps the practice entry to three short steps", () => {
    expect(PRACTICE_STEPS).toHaveLength(3);
    for (const step of PRACTICE_STEPS) {
      expect(step.body.length).toBeLessThan(60);
      expect(step.actionLabel.length).toBeLessThan(16);
    }
  });
});
