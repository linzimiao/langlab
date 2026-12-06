/**
 * Browser-side acoustic feature extraction for speaking practice.
 *
 * The server extracts the reference clip with the same framing. Only the
 * 16-band / RMS / F0 frames are uploaded by default; raw audio remains local
 * unless the learner explicitly opts into retention.
 */

export const FEATURE_VERSION = "feat-1.0";
export const SAMPLE_RATE = 16_000;
export const FRAME_MS = 25;
export const HOP_MS = 10;
export const BAND_COUNT = 16;
const FRAME_SAMPLES = (SAMPLE_RATE * FRAME_MS) / 1000;
const HOP_SAMPLES = (SAMPLE_RATE * HOP_MS) / 1000;
const FFT_SIZE = 512;
const F0_MIN_HZ = 60;
const F0_MAX_HZ = 400;
const MAX_FRAMES = 2001;
const MIN_DURATION_MS = 300;
const BAND_EDGES_HZ = [
  80, 106, 139, 184, 243, 321, 423, 559, 738, 974, 1285, 1697, 2240, 2956, 3902, 5151, 6800,
];

export interface VoiceFeatures {
  feature_version: string;
  sample_rate: number;
  duration_ms: number;
  frame_hop_ms: number;
  rms: number[];
  f0: number[];
  bands: number[][];
}

const HANN = (() => {
  const values = new Float64Array(FRAME_SAMPLES);
  for (let index = 0; index < FRAME_SAMPLES; index += 1) {
    values[index] = 0.5 - 0.5 * Math.cos((2 * Math.PI * index) / (FRAME_SAMPLES - 1));
  }
  return values;
})();

const BAND_BINS = (() => {
  const bins: { low: number; high: number }[] = [];
  for (let index = 0; index < BAND_EDGES_HZ.length - 1; index += 1) {
    const low = Math.min(FFT_SIZE / 2, Math.max(0, Math.round((BAND_EDGES_HZ[index] * FFT_SIZE) / SAMPLE_RATE)));
    const high = Math.min(
      FFT_SIZE / 2,
      Math.max(low + 1, Math.round((BAND_EDGES_HZ[index + 1] * FFT_SIZE) / SAMPLE_RATE)),
    );
    bins.push({ low, high });
  }
  return bins;
})();

export function mixToMono(channels: Float32Array[]): Float32Array {
  if (channels.length === 0) return new Float32Array(0);
  const length = Math.min(...channels.map((channel) => channel.length));
  const mono = new Float32Array(length);
  for (let index = 0; index < length; index += 1) {
    let sum = 0;
    for (const channel of channels) sum += channel[index];
    mono[index] = sum / channels.length;
  }
  return mono;
}

export function resampleLinear(samples: Float32Array, sourceRate: number, targetRate = SAMPLE_RATE): Float32Array {
  if (sourceRate === targetRate || samples.length === 0) return samples;
  const targetLength = Math.max(1, Math.round((samples.length * targetRate) / sourceRate));
  const output = new Float32Array(targetLength);
  const scale = (samples.length - 1) / Math.max(1, targetLength - 1);
  for (let index = 0; index < targetLength; index += 1) {
    const position = index * scale;
    const left = Math.floor(position);
    const right = Math.min(samples.length - 1, left + 1);
    const fraction = position - left;
    output[index] = samples[left] * (1 - fraction) + samples[right] * fraction;
  }
  return output;
}

function fftPower(frame: Float32Array): Float64Array {
  const size = FFT_SIZE;
  const real = new Float64Array(size);
  const imag = new Float64Array(size);
  for (let index = 0; index < frame.length; index += 1) {
    real[index] = frame[index] * HANN[index];
  }
  for (let index = 1, j = 0; index < size; index += 1) {
    let bit = size >> 1;
    for (; j & bit; bit >>= 1) j ^= bit;
    j ^= bit;
    if (index < j) {
      [real[index], real[j]] = [real[j], real[index]];
      [imag[index], imag[j]] = [imag[j], imag[index]];
    }
  }
  for (let length = 2; length <= size; length <<= 1) {
    const angle = (-2 * Math.PI) / length;
    const wReal = Math.cos(angle);
    const wImag = Math.sin(angle);
    for (let start = 0; start < size; start += length) {
      let curReal = 1;
      let curImag = 0;
      for (let offset = 0; offset < length / 2; offset += 1) {
        const even = start + offset;
        const odd = even + length / 2;
        const oddReal = real[odd] * curReal - imag[odd] * curImag;
        const oddImag = real[odd] * curImag + imag[odd] * curReal;
        real[odd] = real[even] - oddReal;
        imag[odd] = imag[even] - oddImag;
        real[even] += oddReal;
        imag[even] += oddImag;
        const nextReal = curReal * wReal - curImag * wImag;
        curImag = curReal * wImag + curImag * wReal;
        curReal = nextReal;
      }
    }
  }
  const power = new Float64Array(size / 2);
  for (let bin = 0; bin < size / 2; bin += 1) {
    power[bin] = real[bin] * real[bin] + imag[bin] * imag[bin];
  }
  return power;
}

function estimateF0(frame: Float32Array, rms: number): number {
  if (rms < 0.004) return 0;
  let mean = 0;
  for (const value of frame) mean += value;
  mean /= frame.length;
  const centered = new Float64Array(frame.length);
  let energy = 0;
  for (let index = 0; index < frame.length; index += 1) {
    const value = frame[index] - mean;
    centered[index] = value;
    energy += value * value;
  }
  if (energy <= 1e-9) return 0;
  const minLag = Math.ceil(SAMPLE_RATE / F0_MAX_HZ);
  const maxLag = Math.floor(SAMPLE_RATE / F0_MIN_HZ);
  let bestLag = 0;
  let best = 0;
  for (let lag = minLag; lag <= maxLag; lag += 1) {
    let correlation = 0;
    for (let index = 0; index + lag < centered.length; index += 1) {
      correlation += centered[index] * centered[index + lag];
    }
    const normalized = correlation / energy;
    if (normalized > best) {
      best = normalized;
      bestLag = lag;
    }
  }
  return best >= 0.45 && bestLag > 0 ? SAMPLE_RATE / bestLag : 0;
}

function extractFrame(frame: Float32Array): { rms: number; f0: number; bands: number[] } {
  let sum = 0;
  for (const value of frame) sum += value * value;
  const rms = Math.sqrt(sum / frame.length);
  const power = fftPower(frame);
  const bands = new Array<number>(BAND_COUNT).fill(0);
  for (let index = 0; index < BAND_BINS.length; index += 1) {
    let value = 0;
    for (let bin = BAND_BINS[index].low; bin < BAND_BINS[index].high; bin += 1) value += power[bin];
    bands[index] = value;
  }
  const total = bands.reduce((acc, value) => acc + value, 0);
  if (total > 1e-12) {
    for (let index = 0; index < bands.length; index += 1) bands[index] /= total;
  }
  return { rms, f0: estimateF0(frame, rms), bands };
}

export function extractFeatures(samples: Float32Array, sourceRate = SAMPLE_RATE): VoiceFeatures {
  const wave = resampleLinear(samples, sourceRate, SAMPLE_RATE);
  if (wave.length === 0) throw new Error("empty audio");
  let count = wave.length < FRAME_SAMPLES ? 1 : 1 + Math.floor((wave.length - FRAME_SAMPLES) / HOP_SAMPLES);
  count = Math.min(count, MAX_FRAMES);
  const rms: number[] = [];
  const f0: number[] = [];
  const bands: number[][] = [];
  const frame = new Float32Array(FRAME_SAMPLES);
  for (let index = 0; index < count; index += 1) {
    const offset = index * HOP_SAMPLES;
    frame.fill(0);
    const available = Math.min(FRAME_SAMPLES, wave.length - offset);
    frame.set(wave.subarray(offset, offset + Math.max(0, available)));
    const result = extractFrame(frame);
    rms.push(Number(result.rms.toFixed(5)));
    f0.push(Number(result.f0.toFixed(1)));
    bands.push(result.bands.map((value) => Number(value.toFixed(4))));
  }
  return {
    feature_version: FEATURE_VERSION,
    sample_rate: SAMPLE_RATE,
    duration_ms: Math.max(MIN_DURATION_MS, Math.min(20_000, Math.round((wave.length / SAMPLE_RATE) * 1000))),
    frame_hop_ms: HOP_MS,
    rms,
    f0,
    bands,
  };
}

function percentile(values: number[], ratio: number): number {
  if (values.length === 0) return 0;
  const sorted = [...values].sort((left, right) => left - right);
  const position = Math.min(sorted.length - 1, Math.max(0, Math.round((sorted.length - 1) * ratio)));
  return sorted[position];
}

export function trimFeatures(features: VoiceFeatures): VoiceFeatures {
  const frames = features.rms.length;
  if (frames === 0) return features;
  const threshold = Math.max(0.0035, percentile(features.rms, 0.9) * 0.07);
  let first = -1;
  let last = -1;
  for (let index = 0; index < frames; index += 1) {
    if (features.rms[index] >= threshold) {
      if (first < 0) first = index;
      last = index;
    }
  }
  if (first < 0) return features;
  const start = Math.max(0, first - 5);
  const end = Math.min(frames, last + 6);
  if (start === 0 && end === frames) return features;
  const sliced = end - start;
  return {
    ...features,
    duration_ms: Math.max(MIN_DURATION_MS, sliced * features.frame_hop_ms + FRAME_MS - HOP_MS),
    rms: features.rms.slice(start, end),
    f0: features.f0.slice(start, end),
    bands: features.bands.slice(start, end),
  };
}

export async function decodeAudioToMono(blob: Blob): Promise<Float32Array> {
  const context = new AudioContext();
  try {
    const buffer = await context.decodeAudioData(await blob.arrayBuffer());
    const channels: Float32Array[] = [];
    for (let channel = 0; channel < buffer.numberOfChannels; channel += 1) {
      channels.push(buffer.getChannelData(channel));
    }
    return resampleLinear(mixToMono(channels), buffer.sampleRate, SAMPLE_RATE);
  } finally {
    void context.close();
  }
}

export async function featuresFromBlob(blob: Blob): Promise<VoiceFeatures> {
  const samples = await decodeAudioToMono(blob);
  const extracted = extractFeatures(samples, SAMPLE_RATE);
  return trimFeatures(extracted);
}

export interface PreviewFrame {
  t_ms: number;
  rms: number;
  f0: number;
  bands: number[];
}

export function downsampleFrames(features: VoiceFeatures, limit = 180): PreviewFrame[] {
  const frames = features.rms.length;
  if (frames === 0) return [];
  const step = Math.max(1, Math.ceil(frames / limit));
  const indices: number[] = [];
  for (let index = 0; index < frames; index += step) indices.push(index);
  if (indices[indices.length - 1] !== frames - 1) indices.push(frames - 1);
  return indices.map((index) => ({
    t_ms: index * features.frame_hop_ms,
    rms: Number(features.rms[index].toFixed(4)),
    f0: Number(features.f0[index].toFixed(1)),
    bands: features.bands[index],
  }));
}

export function summary(features: VoiceFeatures): {
  durationMs: number;
  voicedRatio: number;
  f0Mean: number;
  peak: number;
} {
  const frames = features.rms.length;
  if (frames === 0) return { durationMs: features.duration_ms, voicedRatio: 0, f0Mean: 0, peak: 0 };
  const voiced = features.f0.filter((value) => value > 0);
  return {
    durationMs: features.duration_ms,
    voicedRatio: voiced.length / frames,
    f0Mean: voiced.length ? voiced.reduce((sum, value) => sum + value, 0) / voiced.length : 0,
    peak: percentile(features.rms, 0.9),
  };
}
