export interface TimingCalibration {
  offsetMs: number;
  scale: number;
}

export const DEFAULT_CALIBRATION: TimingCalibration = { offsetMs: 0, scale: 1 };
export const OFFSET_MIN_MS = -500;
export const OFFSET_MAX_MS = 500;
export const SCALE_MIN = 0.98;
export const SCALE_MAX = 1.02;

export function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

export function normalizeCalibration(input: unknown): TimingCalibration {
  if (!input || typeof input !== "object") return { ...DEFAULT_CALIBRATION };
  const raw = input as Partial<TimingCalibration>;
  const offset = Number(raw.offsetMs);
  const scale = Number(raw.scale);
  return {
    offsetMs: Number.isFinite(offset)
      ? clamp(Math.round(offset), OFFSET_MIN_MS, OFFSET_MAX_MS)
      : 0,
    scale: Number.isFinite(scale) ? clamp(scale, SCALE_MIN, SCALE_MAX) : 1,
  };
}

export function toContentTime(mediaMs: number, calibration: TimingCalibration): number {
  return mediaMs * calibration.scale + calibration.offsetMs;
}

export function toMediaTime(contentMs: number, calibration: TimingCalibration): number {
  return (contentMs - calibration.offsetMs) / calibration.scale;
}

export function calibrationLabel(calibration: TimingCalibration): string {
  const offset = calibration.offsetMs;
  if (offset === 0) return "0 ms";
  return `${offset > 0 ? "+" : ""}${offset} ms`;
}
