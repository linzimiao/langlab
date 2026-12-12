import { describe, expect, it } from "vitest";
import {
  toggleTranslation,
  translatedSentenceText,
  translationFlag,
  visibleTranslation,
} from "./language";

describe("workbench translation surface", () => {
  it("keeps Chinese hidden by default", () => {
    expect(visibleTranslation(false, { translationZh: "你好" })).toBeNull();
  });

  it("shows a sentence-level translation when enabled", () => {
    expect(visibleTranslation(true, { translationZh: "  第一句\n译文  " })).toBe("第一句 译文");
    expect(visibleTranslation(true, { translation_zh: "旧字段" })).toBe("旧字段");
  });

  it("does not render placeholders for missing translations", () => {
    expect(translatedSentenceText({ translationZh: null })).toBeNull();
    expect(translatedSentenceText({ translationZh: "   " })).toBeNull();
    expect(visibleTranslation(true, { translationZh: "" })).toBeNull();
  });

  it("restores only explicit viewer-state booleans", () => {
    expect(translationFlag(true)).toBe(true);
    expect(translationFlag(false)).toBe(false);
    expect(translationFlag(undefined)).toBe(false);
    expect(translationFlag("1")).toBe(false);
  });

  it("toggles without mutating the previous flag", () => {
    expect(toggleTranslation(false)).toBe(true);
    expect(toggleTranslation(true)).toBe(false);
  });
});
