import { describe, expect, it } from "vitest";
import {
  activeCueIndex,
  activeWord,
  clamp,
  formatRate,
  formatTime,
  formatTimePrecise,
  levelLabel,
  percent,
  phenomenonLabel,
  subtitleLines,
  subtitleModeLabel,
  uniqueSpeakers,
} from "./lib";
import type { Cue, WordAnchor } from "./types";

function word(id: string, surface: string, start: number, end: number): WordAnchor {
  return {
    id,
    occurrence_id: `occ-${id}`,
    idx: 0,
    surface,
    start,
    end,
    confidence: 1,
    is_uncertain: false,
  };
}

function cue(overrides: Partial<Cue> = {}): Cue {
  return {
    id: "cue-1",
    idx: 0,
    utterance_id: "utt-1",
    speaker: "Alex",
    speaker_color: null,
    start: 10,
    end: 14,
    text: "I am going to take a look at it.",
    spoken_text: "I'm gonna take a look at it.",
    words: [
      word("w1", "I", 10, 10.3),
      word("w2", "am", 10.3, 10.6),
      word("w3", "going", 10.6, 11),
    ],
    phenomena: [],
    ...overrides,
  };
}

describe("formatTime", () => {
  it("formats seconds as m:ss", () => {
    expect(formatTime(0)).toBe("0:00");
    expect(formatTime(65)).toBe("1:05");
    expect(formatTime(3599.9)).toBe("59:59");
  });

  it("falls back to 0:00 for invalid values", () => {
    expect(formatTime(-4)).toBe("0:00");
    expect(formatTime(Number.NaN)).toBe("0:00");
  });
});

describe("formatTimePrecise", () => {
  it("keeps one decimal for sub-second anchors", () => {
    expect(formatTimePrecise(0.34)).toBe("0:00.3");
    expect(formatTimePrecise(65.78)).toBe("1:05.7");
    expect(formatTimePrecise(-2)).toBe("0:00.0");
  });
});

describe("formatRate", () => {  it("drops redundant decimals", () => {
    expect(formatRate(1)).toBe("1x");
    expect(formatRate(0.25)).toBe("0.25x");
    expect(formatRate(1.5)).toBe("1.5x");
    expect(formatRate(0.5)).toBe("0.5x");
    expect(formatRate(4)).toBe("4x");
  });
});

describe("activeCueIndex", () => {
  const cues = [
    cue({ id: "a", start: 0, end: 5 }),
    cue({ id: "b", start: 5, end: 9 }),
    cue({ id: "c", start: 9, end: 20 }),
  ];

  it("returns the last cue that has started", () => {
    expect(activeCueIndex(cues, 0.1)).toBe(0);
    expect(activeCueIndex(cues, 4.99)).toBe(0);
    expect(activeCueIndex(cues, 5)).toBe(1);
    expect(activeCueIndex(cues, 15)).toBe(2);
  });

  it("clamps to the first cue before the timeline and handles empty input", () => {
    expect(activeCueIndex(cues, -3)).toBe(0);
    expect(activeCueIndex([], 3)).toBe(-1);
  });
});

describe("activeWord", () => {
  const cues = cue();

  it("finds the word containing the current time", () => {
    expect(activeWord(cues, 10.1)?.id).toBe("w1");
    expect(activeWord(cues, 10.45)?.id).toBe("w2");
    expect(activeWord(cues, 10.8)?.id).toBe("w3");
  });

  it("returns null in gaps or without a cue", () => {
    expect(activeWord(cues, 12)).toBeNull();
    expect(activeWord(null, 10.1)).toBeNull();
  });
});

describe("subtitleLines", () => {
  const cues = cue();

  it("switches between standard, spoken, dual and off", () => {
    expect(subtitleLines(cues, "standard")).toEqual({
      primary: "I am going to take a look at it.",
      secondary: null,
    });
    expect(subtitleLines(cues, "spoken")?.primary).toBe("I'm gonna take a look at it.");
    expect(subtitleLines(cues, "dual")?.secondary).toBe("I'm gonna take a look at it.");
    expect(subtitleLines(cues, "off")).toBeNull();
    expect(subtitleLines(null, "dual")).toBeNull();
  });

  it("does not duplicate a secondary line when spoken equals standard", () => {
    const plain = cue({ text: "Same line.", spoken_text: "Same line." });
    expect(subtitleLines(plain, "dual")).toEqual({ primary: "Same line.", secondary: null });
    expect(subtitleLines(plain, "spoken")?.primary).toBe("Same line.");
  });
});

describe("labels and math helpers", () => {
  it("maps levels and phenomena to Chinese labels", () => {
    expect(levelLabel("phenomenon")).toBe("发音现象");
    expect(phenomenonLabel("weak_form")).toBe("弱读");
    expect(phenomenonLabel("self_repair")).toBe("自我修正");
    expect(phenomenonLabel("unknown_kind")).toBe("unknown_kind");
    expect(phenomenonLabel(null)).toBe("现象");
  });

  it("maps subtitle modes", () => {
    expect(subtitleModeLabel("dual")).toBe("双语");
    expect(subtitleModeLabel("off")).toBe("关闭");
  });

  it("clamps and computes bounded percentages", () => {
    expect(clamp(5, 0, 3)).toBe(3);
    expect(clamp(-1, 0, 3)).toBe(0);
    expect(percent(5, 10)).toBe(50);
    expect(percent(20, 10)).toBe(100);
    expect(percent(1, 0)).toBe(0);
  });

  it("collects unique speakers in encounter order", () => {
    const cues = [
      cue({ id: "a", speaker: "Alex" }),
      cue({ id: "b", speaker: "Mia" }),
      cue({ id: "c", speaker: "Alex" }),
    ];
    expect(uniqueSpeakers(cues)).toEqual(["Alex", "Mia"]);
  });
});
