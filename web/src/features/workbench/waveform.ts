export const WAVEFORM_BUCKETS = 800;
export const WAVEFORM_TIMEOUT_MS = 8000;
const CACHE_DB = "langlab-workbench-waveform";
const CACHE_STORE = "peaks";

export interface WaveformReady {
  status: "ready";
  buckets: number;
  peaks: number[];
  source: "cache" | "decode";
}

export interface WaveformUnavailable {
  status: "unavailable";
  reason: string;
}

export type WaveformResult = WaveformReady | WaveformUnavailable;

export function waveformCacheKey(url: string, revision: string | null | undefined): string {
  return `${url}::${revision || "r0"}`;
}

export function computePeaks(channels: Float32Array[], buckets = WAVEFORM_BUCKETS): number[] {
  if (!channels.length) return new Array(buckets).fill(0);
  const sampleCount = channels[0].length;
  if (!sampleCount) return new Array(buckets).fill(0);
  const peaks = new Array<number>(buckets).fill(0);
  for (let bucket = 0; bucket < buckets; bucket += 1) {
    const start = Math.floor((bucket * sampleCount) / buckets);
    const end = Math.max(start + 1, Math.floor(((bucket + 1) * sampleCount) / buckets));
    let peak = 0;
    for (const channel of channels) {
      const limit = Math.min(end, channel.length);
      for (let index = start; index < limit; index += 1) {
        const value = Math.abs(channel[index]);
        if (value > peak) peak = value;
      }
    }
    peaks[bucket] = Math.min(1, peak);
  }
  return peaks;
}

async function openCache(): Promise<IDBDatabase | null> {
  if (typeof indexedDB === "undefined") return null;
  return new Promise((resolve) => {
    const request = indexedDB.open(CACHE_DB, 1);
    request.onupgradeneeded = () => {
      const db = request.result;
      if (!db.objectStoreNames.contains(CACHE_STORE)) {
        db.createObjectStore(CACHE_STORE);
      }
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => resolve(null);
    request.onblocked = () => resolve(null);
  });
}

async function readCache(key: string): Promise<number[] | null> {
  const db = await openCache();
  if (!db) return null;
  return new Promise((resolve) => {
    try {
      const request = db.transaction(CACHE_STORE, "readonly").objectStore(CACHE_STORE).get(key);
      request.onsuccess = () => {
        const value = request.result;
        db.close();
        resolve(
          value && Array.isArray(value.peaks) && value.peaks.length === WAVEFORM_BUCKETS
            ? (value.peaks as number[])
            : null,
        );
      };
      request.onerror = () => {
        db.close();
        resolve(null);
      };
    } catch {
      db.close();
      resolve(null);
    }
  });
}

async function writeCache(key: string, peaks: number[]): Promise<void> {
  const db = await openCache();
  if (!db) return;
  await new Promise<void>((resolve) => {
    try {
      const transaction = db.transaction(CACHE_STORE, "readwrite");
      transaction.objectStore(CACHE_STORE).put({ peaks, cachedAt: Date.now() }, key);
      transaction.oncomplete = () => {
        db.close();
        resolve();
      };
      transaction.onerror = () => {
        db.close();
        resolve();
      };
      transaction.onabort = () => {
        db.close();
        resolve();
      };
    } catch {
      db.close();
      resolve();
    }
  });
}

export interface WaveformDeps {
  fetchImpl?: typeof fetch;
  decodeImpl?: (buffer: ArrayBuffer) => Promise<AudioBuffer>;
  cacheRead?: (key: string) => Promise<number[] | null>;
  cacheWrite?: (key: string, peaks: number[]) => Promise<void>;
  timeoutMs?: number;
  buckets?: number;
}

async function decodeWithTimeout(
  buffer: ArrayBuffer,
  decode: (buffer: ArrayBuffer) => Promise<AudioBuffer>,
  timeoutMs: number,
): Promise<AudioBuffer> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const timeout = new Promise<never>((_, reject) => {
    timer = setTimeout(() => reject(new Error("waveform decode timeout")), timeoutMs);
  });
  try {
    return await Promise.race([decode(buffer), timeout]);
  } finally {
    if (timer !== undefined) clearTimeout(timer);
  }
}

async function defaultDecode(buffer: ArrayBuffer): Promise<AudioBuffer> {
  const Ctor =
    typeof window !== "undefined"
      ? window.AudioContext ??
        (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
      : undefined;
  if (!Ctor) throw new Error("AudioContext unavailable");
  const context = new Ctor();
  try {
    return await context.decodeAudioData(buffer);
  } finally {
    void context.close?.();
  }
}

export async function decodeWaveform(
  url: string,
  deps: WaveformDeps = {},
): Promise<WaveformResult> {
  const fetchImpl = deps.fetchImpl ?? fetch;
  const decode = deps.decodeImpl ?? defaultDecode;
  const buckets = deps.buckets ?? WAVEFORM_BUCKETS;
  try {
    const response = await fetchImpl(url);
    if (!response.ok) {
      return { status: "unavailable", reason: `http ${response.status}` };
    }
    const buffer = await response.arrayBuffer();
    const audio = await decodeWithTimeout(
      buffer,
      decode,
      deps.timeoutMs ?? WAVEFORM_TIMEOUT_MS,
    );
    const channels: Float32Array[] = [];
    for (let index = 0; index < audio.numberOfChannels; index += 1) {
      channels.push(audio.getChannelData(index));
    }
    return { status: "ready", buckets, peaks: computePeaks(channels, buckets), source: "decode" };
  } catch (error) {
    return {
      status: "unavailable",
      reason: error instanceof Error ? error.message : "decode failed",
    };
  }
}

export async function loadWaveform(
  url: string,
  revision: string | null | undefined,
  deps: WaveformDeps = {},
): Promise<WaveformResult> {
  const key = waveformCacheKey(url, revision);
  const buckets = deps.buckets ?? WAVEFORM_BUCKETS;
  const cacheRead = deps.cacheRead ?? readCache;
  const cacheWrite = deps.cacheWrite ?? writeCache;
  const cached = await cacheRead(key).catch(() => null);
  if (cached && cached.length === buckets) {
    return {
      status: "ready",
      buckets: cached.length,
      peaks: cached,
      source: "cache",
    };
  }
  const result = await decodeWaveform(url, deps);
  if (result.status === "ready") {
    await cacheWrite(key, result.peaks).catch(() => undefined);
  }
  return result;
}
