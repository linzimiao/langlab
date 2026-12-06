import { describe, expect, it } from "vitest";
import { resolveFlag } from "./featureFlags";
import type { ResearchFlags } from "./types";

const payload: ResearchFlags = {
  research_id: "rs_0123456789abcdef0123456789abcdef",
  flags: {
    "speaking.reverse": {
      key: "speaking.reverse",
      enabled: true,
      variant: "reverse_on",
      source: "experiment",
      experiment_key: "exp-speaking-reverse",
      rollout: 100,
    },
  },
};

describe("resolveFlag", () => {
  it("uses the environment fallback before flags are available", () => {
    const resolved = resolveFlag(null, "speaking.reverse", {
      enabled: false,
      variant: "control",
    });
    expect(resolved).toEqual({
      enabled: false,
      variant: "control",
      source: "env",
      loading: false,
    });
  });

  it("adopts the API flag variant and source", () => {
    const resolved = resolveFlag(payload, "speaking.reverse", {
      enabled: false,
      variant: "control",
    });
    expect(resolved.enabled).toBe(true);
    expect(resolved.variant).toBe("reverse_on");
    expect(resolved.source).toBe("experiment");
  });

  it("keeps an explicit API disable instead of falling back", () => {
    const disabled: ResearchFlags = {
      ...payload,
      flags: {
        "speaking.reverse": {
          ...payload.flags["speaking.reverse"],
          enabled: false,
          variant: "control",
          source: "flag",
        },
      },
    };
    const resolved = resolveFlag(disabled, "speaking.reverse", {
      enabled: true,
      variant: "reverse_on",
    });
    expect(resolved.enabled).toBe(false);
    expect(resolved.variant).toBe("control");
    expect(resolved.source).toBe("flag");
  });
});
