import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  clearWritingJump,
  readWritingJump,
  requestSourceJump,
} from "./sourceJump";

function storageMock() {
  const store = new Map<string, string>();
  return {
    getItem: (key: string) => store.get(key) ?? null,
    setItem: (key: string, value: string) => {
      store.set(key, value);
    },
    removeItem: (key: string) => {
      store.delete(key);
    },
    clear: () => store.clear(),
  };
}

describe("writing source jump", () => {
  beforeEach(() => {
    vi.stubGlobal("window", { sessionStorage: storageMock() });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("round-trips a jump and stamps requested_at", () => {
    requestSourceJump({
      source_module: "reading",
      content_item_id: "doc-1",
      anchor_id: "token-9",
      sentence_id: "sentence-3",
      start_ms: 4200,
      end_ms: 5100,
      text: "sales process",
      item_type: "chunk",
    });
    const jump = readWritingJump("reading");
    expect(jump).not.toBeNull();
    expect(jump?.anchor_id).toBe("token-9");
    expect(jump?.sentence_id).toBe("sentence-3");
    expect(jump?.start_ms).toBe(4200);
    expect(jump?.requested_at).toBeGreaterThan(0);
  });

  it("returns null for another module and clears the entry", () => {
    requestSourceJump({
      source_module: "listening",
      content_item_id: "segment-1",
      anchor_id: "unit-2",
    });
    expect(readWritingJump("reading")).toBeNull();
    expect(readWritingJump("listening")?.content_item_id).toBe("segment-1");
    clearWritingJump();
    expect(readWritingJump()).toBeNull();
  });

  it("ignores malformed storage without throwing", () => {
    window.sessionStorage.setItem("langlab.writing.jump", "{not-json");
    expect(readWritingJump()).toBeNull();
  });
});
