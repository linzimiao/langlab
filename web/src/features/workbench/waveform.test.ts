import { describe, expect, it, vi } from "vitest";
import {
  WAVEFORM_BUCKETS,
  computePeaks,
  decodeWaveform,
  loadWaveform,
  waveformCacheKey,
} from "./waveform";

function audioBuffer(channels: number[][]): AudioBuffer {
  return {
    numberOfChannels: channels.length,
    getChannelData: (index: number) => Float32Array.from(channels[index]),
  } as unknown as AudioBuffer;
}

function okResponse(): Response {
  return {
    ok: true,
    status: 200,
    arrayBuffer: async () => new ArrayBuffer(16),
  } as unknown as Response;
}

describe("computePeaks", () => {
  it("keeps the max absolute sample per bucket across channels", () => {
    const peaks = computePeaks(
      [
        Float32Array.from([0.1, -0.8, 0.2, 0.3]),
        Float32Array.from([0.5, 0.2, -0.9, 0.1]),
      ],
      2,
    );
    expect(peaks[0]).toBeCloseTo(0.8, 5);
    expect(peaks[1]).toBeCloseTo(0.9, 5);
  });

  it("returns 800 buckets by default and never exceeds 1", () => {
    const samples = Float32Array.from(Array.from({ length: 1600 }, (_, i) => (i % 2 ? 1.4 : -0.2)));
    const peaks = computePeaks([samples]);
    expect(peaks).toHaveLength(WAVEFORM_BUCKETS);
    expect(Math.max(...peaks)).toBe(1);
    expect(peaks.every((peak) => peak >= 0 && peak <= 1)).toBe(true);
  });

  it("returns zeros for empty audio", () => {
    expect(computePeaks([], 3)).toEqual([0, 0, 0]);
    expect(computePeaks([new Float32Array(0)], 2)).toEqual([0, 0]);
  });
});

describe("waveformCacheKey", () => {
  it("includes both url and revision", () => {
    expect(waveformCacheKey("/media/a.wav", "rev-1")).toBe("/media/a.wav::rev-1");
    expect(waveformCacheKey("/media/a.wav", null)).toBe("/media/a.wav::r0");
  });
});

describe("decodeWaveform", () => {
  it("decodes real channel data into peaks", async () => {
    const result = await decodeWaveform("/media/a.wav", {
      fetchImpl: vi.fn(async () => okResponse()),
      decodeImpl: async () => audioBuffer([[0, 0.25, -0.5], [0.75, 0, 0]]),
      buckets: 3,
    });
    expect(result).toEqual({
      status: "ready",
      buckets: 3,
      peaks: [0.75, 0.25, 0.5],
      source: "decode",
    });
  });

  it("reports unavailable on http failure without fabricating peaks", async () => {
    const result = await decodeWaveform("/media/a.wav", {
      fetchImpl: vi.fn(async () => ({ ok: false, status: 404 }) as Response),
    });
    expect(result).toEqual({ status: "unavailable", reason: "http 404" });
  });

  it("reports unavailable when decode throws", async () => {
    const result = await decodeWaveform("/media/a.wav", {
      fetchImpl: vi.fn(async () => okResponse()),
      decodeImpl: async () => {
        throw new Error("bad audio");
      },
    });
    expect(result).toEqual({ status: "unavailable", reason: "bad audio" });
  });

  it("reports unavailable after the decode timeout", async () => {
    const result = await decodeWaveform("/media/a.wav", {
      fetchImpl: vi.fn(async () => okResponse()),
      decodeImpl: () => new Promise<AudioBuffer>(() => undefined),
      timeoutMs: 5,
    });
    expect(result.status).toBe("unavailable");
    if (result.status === "unavailable") {
      expect(result.reason).toContain("timeout");
    }
  });
});

describe("loadWaveform", () => {
  it("uses a full cached peak list without decoding", async () => {
    const cached = new Array(WAVEFORM_BUCKETS).fill(0.4);
    const decodeImpl = vi.fn(async () => audioBuffer([[0.9]]));
    const result = await loadWaveform("/media/a.wav", "rev-1", {
      cacheRead: async () => cached,
      decodeImpl,
    });
    expect(result).toMatchObject({ status: "ready", source: "cache", buckets: 800 });
    expect(decodeImpl).not.toHaveBeenCalled();
  });

  it("writes decoded peaks to the cache", async () => {
    const cacheWrite = vi.fn(async () => undefined);
    const result = await loadWaveform("/media/a.wav", "rev-2", {
      cacheRead: async () => null,
      cacheWrite,
      fetchImpl: vi.fn(async () => okResponse()),
      decodeImpl: async () => audioBuffer([[0.25, -0.5]]),
      buckets: 2,
    });
    expect(result).toMatchObject({ status: "ready", source: "decode", peaks: [0.25, 0.5] });
    expect(cacheWrite).toHaveBeenCalledWith("/media/a.wav::rev-2", [0.25, 0.5]);
  });

  it("falls back to decoding when the cache read fails", async () => {
    const result = await loadWaveform("/media/a.wav", "rev-3", {
      cacheRead: async () => {
        throw new Error("idb blocked");
      },
      cacheWrite: async () => undefined,
      fetchImpl: vi.fn(async () => okResponse()),
      decodeImpl: async () => audioBuffer([[0.1, 0.2]]),
      buckets: 2,
    });
    expect(result).toMatchObject({ status: "ready", source: "decode" });
  });
});
