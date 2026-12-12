import { describe, expect, it } from "vitest";
import {
  DEFAULT_CALIBRATION,
  OFFSET_MAX_MS,
  OFFSET_MIN_MS,
  SCALE_MAX,
  SCALE_MIN,
  calibrationLabel,
  normalizeCalibration,
  toContentTime,
  toMediaTime,
} from "./calibration";

describe("normalizeCalibration", () => {
  it("returns defaults for missing or invalid input", () => {
    expect(normalizeCalibration(undefined)).toEqual(DEFAULT_CALIBRATION);
    expect(normalizeCalibration(null)).toEqual(DEFAULT_CALIBRATION);
    expect(normalizeCalibration({ offsetMs: "nope", scale: "nope" })).toEqual(
      DEFAULT_CALIBRATION,
    );
  });

  it("clamps offset and scale to the contract ranges", () => {
    expect(normalizeCalibration({ offsetMs: 700, scale: 1 })).toEqual({
      offsetMs: OFFSET_MAX_MS,
      scale: 1,
    });
    expect(normalizeCalibration({ offsetMs: -700, scale: 1 })).toEqual({
      offsetMs: OFFSET_MIN_MS,
      scale: 1,
    });
    expect(normalizeCalibration({ offsetMs: 0, scale: 1.2 })).toEqual({
      offsetMs: 0,
      scale: SCALE_MAX,
    });
    expect(normalizeCalibration({ offsetMs: 0, scale: 0.5 })).toEqual({
      offsetMs: 0,
      scale: SCALE_MIN,
    });
  });

  it("rounds fractional offsets", () => {
    expect(normalizeCalibration({ offsetMs: 119.6, scale: 1 }).offsetMs).toBe(120);
  });
});

describe("content/media time conversion", () => {
  it("round-trips content and media time", () => {
    const calibration = { offsetMs: 120, scale: 1.01 };
    for (const mediaMs of [0, 1_000, 65_500, 224_160]) {
      const content = toContentTime(mediaMs, calibration);
      expect(toMediaTime(content, calibration)).toBeCloseTo(mediaMs, 6);
    }
  });

  it("positive offset moves content earlier on the media timeline", () => {
    const calibration = { offsetMs: 120, scale: 1 };
    expect(toContentTime(1_000, calibration)).toBe(1_120);
    expect(toMediaTime(1_120, calibration)).toBe(1_000);
    expect(toMediaTime(0, calibration)).toBe(-120);
  });

  it("keeps the media clock unchanged for the default calibration", () => {
    expect(toContentTime(12_345, DEFAULT_CALIBRATION)).toBe(12_345);
    expect(toMediaTime(12_345, DEFAULT_CALIBRATION)).toBe(12_345);
  });
});

describe("calibrationLabel", () => {
  it("renders signed milliseconds", () => {
    expect(calibrationLabel({ offsetMs: 0, scale: 1 })).toBe("0 ms");
    expect(calibrationLabel({ offsetMs: 120, scale: 1 })).toBe("+120 ms");
    expect(calibrationLabel({ offsetMs: -500, scale: 1 })).toBe("-500 ms");
  });
});
