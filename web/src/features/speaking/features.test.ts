import { describe, expect, it } from "vitest";
import {
  BAND_COUNT,
  FEATURE_VERSION,
  SAMPLE_RATE,
  downsampleFrames,
  extractFeatures,
  mixToMono,
  resampleLinear,
  summary,
  trimFeatures,
  type VoiceFeatures,
} from "./features";

function tone(frequency: number, seconds: number, rate = SAMPLE_RATE, amplitude = 1): Float32Array {
  const samples = new Float32Array(Math.round(seconds * rate));
  for (let index = 0; index < samples.length; index += 1) {
    samples[index] = amplitude * Math.sin((2 * Math.PI * frequency * index) / rate);
  }
  return samples;
}

function featuresFrom(rows: { rms: number; f0: number }[]): VoiceFeatures {
  return {
    feature_version: FEATURE_VERSION,
    sample_rate: SAMPLE_RATE,
    duration_ms: 1000,
    frame_hop_ms: 10,
    rms: rows.map((row) => row.rms),
    f0: rows.map((row) => row.f0),
    bands: rows.map(() => new Array<number>(BAND_COUNT).fill(1 / BAND_COUNT)),
  };
}

describe("extractFeatures", () => {
  it("frames a 220 Hz tone into hop-aligned feature rows", () => {
    const features = extractFeatures(tone(220, 1));

    expect(features.feature_version).toBe(FEATURE_VERSION);
    expect(features.sample_rate).toBe(SAMPLE_RATE);
    expect(features.duration_ms).toBe(1000);
    expect(features.frame_hop_ms).toBe(10);
    expect(features.rms).toHaveLength(98);
    expect(features.bands).toHaveLength(98);
    expect(features.rms[40]).toBeCloseTo(Math.SQRT1_2, 2);

    const voiced = features.f0.filter((value) => value > 0);
    expect(voiced.length).toBeGreaterThan(90);
    const sorted = [...voiced].sort((left, right) => left - right);
    expect(sorted[Math.floor(sorted.length / 2)]).toBeCloseTo(220, -1);

    const bandTotal = features.bands[40].reduce((sum, value) => sum + value, 0);
    expect(bandTotal).toBeCloseTo(1, 2);
    expect(features.bands[40].every((value) => value >= 0)).toBe(true);
  });

  it("reports silence as unvoiced with near-zero energy", () => {
    const features = extractFeatures(new Float32Array(SAMPLE_RATE));

    expect(features.rms.every((value) => value === 0)).toBe(true);
    expect(features.f0.every((value) => value === 0)).toBe(true);
  });

  it("rejects empty audio", () => {
    expect(() => extractFeatures(new Float32Array(0))).toThrow("empty audio");
  });
});

describe("resampleLinear and mixToMono", () => {
  it("doubles the sample count when upsampling 8 kHz to 16 kHz", () => {
    const source = new Float32Array(4000);
    for (let index = 0; index < source.length; index += 1) source[index] = index / source.length;
    const output = resampleLinear(source, 8000, 16000);

    expect(output).toHaveLength(8000);
    expect(output[4000]).toBeCloseTo(0.5, 3);
    expect(output[7999]).toBeCloseTo(1, 1);
  });

  it("returns the input unchanged at the target rate", () => {
    const source = tone(200, 0.1);
    expect(resampleLinear(source, SAMPLE_RATE, SAMPLE_RATE)).toBe(source);
  });

  it("averages stereo channels to mono", () => {
    const mono = mixToMono([new Float32Array([1, 0.5]), new Float32Array([-1, 0.5])]);

    expect(Array.from(mono)).toEqual([0, 0.5]);
    expect(mixToMono([]).length).toBe(0);
  });
});

describe("trimFeatures", () => {
  it("cuts leading and trailing silence while keeping frame count aligned", () => {
    const rows = Array.from({ length: 60 }, (_, index) => ({
      rms: index >= 20 && index < 30 ? 0.2 : 0,
      f0: index >= 20 && index < 30 ? 180 : 0,
    }));
    const trimmed = trimFeatures(featuresFrom(rows));

    expect(trimmed.rms).toHaveLength(20);
    expect(trimmed.f0[0]).toBe(0);
    expect(trimmed.duration_ms).toBe(300);
    expect(trimmed.feature_version).toBe(FEATURE_VERSION);
  });

  it("keeps an all-silent take intact so the caller can flag it", () => {
    const features = featuresFrom(Array.from({ length: 30 }, () => ({ rms: 0, f0: 0 })));
    expect(trimFeatures(features)).toBe(features);
  });
});

describe("downsampleFrames and summary", () => {
  const features = featuresFrom(
    Array.from({ length: 100 }, (_, index) => ({
      rms: index / 100,
      f0: index < 50 ? 0 : 150,
    })),
  );

  it("caps preview frames and always includes the last frame", () => {
    const frames = downsampleFrames(features, 10);

    expect(frames.length).toBeLessThanOrEqual(11);
    expect(frames[0].t_ms).toBe(0);
    expect(frames[frames.length - 1].t_ms).toBe(990);
    expect(frames[frames.length - 1].bands).toHaveLength(BAND_COUNT);
  });

  it("summarizes voiced ratio, mean pitch and peak energy", () => {
    const result = summary(features);

    expect(result.durationMs).toBe(1000);
    expect(result.voicedRatio).toBeCloseTo(0.5, 5);
    expect(result.f0Mean).toBeCloseTo(150, 5);
    expect(result.peak).toBeGreaterThan(0.5);
  });

  it("handles empty frame lists without throwing", () => {
    const empty = featuresFrom([]);
    expect(downsampleFrames(empty)).toEqual([]);
    expect(summary(empty)).toEqual({ durationMs: 1000, voicedRatio: 0, f0Mean: 0, peak: 0 });
  });
});
