import { useEffect, useMemo, useRef, useState } from "react";
import { loadWaveform, type WaveformResult } from "./waveform";

export interface WaveSpan {
  uid: string;
  startMs: number | null;
  endMs: number | null;
}

interface AudioTrackProps {
  url: string;
  revision?: string | null;
  durationMs: number;
  playheadMs: number;
  sentences: WaveSpan[];
  chunks: WaveSpan[];
  currentSentenceUid: string | null;
  onSeek: (ms: number) => void;
}

function isReady(result: WaveformResult): result is Extract<WaveformResult, { status: "ready" }> {
  return result.status === "ready";
}

function spanStyle(startMs: number | null, endMs: number | null, durationMs: number) {
  if (startMs === null || endMs === null || durationMs <= 0) return null;
  const left = Math.max(0, Math.min(100, (startMs / durationMs) * 100));
  const right = Math.max(0, Math.min(100, (endMs / durationMs) * 100));
  if (right <= left) return null;
  return { left: `${left}%`, width: `${right - left}%` };
}

export function AudioTrack({
  url,
  revision,
  durationMs,
  playheadMs,
  sentences,
  chunks,
  currentSentenceUid,
  onSeek,
}: AudioTrackProps) {
  const [result, setResult] = useState<WaveformResult | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [width, setWidth] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setResult(null);
    void loadWaveform(url, revision).then((next) => {
      if (!cancelled) setResult(next);
    });
    return () => {
      cancelled = true;
    };
  }, [url, revision]);

  useEffect(() => {
    const node = containerRef.current;
    if (!node || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver((entries) => {
      const rect = entries[0]?.contentRect;
      if (rect) setWidth(rect.width);
    });
    observer.observe(node);
    setWidth(node.getBoundingClientRect().width);
    return () => observer.disconnect();
  }, []);

  const peaks = result && isReady(result) ? result.peaks : null;
  const peakStats = useMemo(() => {
    if (!peaks) return { max: 0, sum: 0 };
    let max = 0;
    let sum = 0;
    for (const value of peaks) {
      if (value > max) max = value;
      sum += value;
    }
    return { max, sum };
  }, [peaks]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !peaks || width <= 0) return;
    const ratio = window.devicePixelRatio || 1;
    const height = 48;
    canvas.width = Math.max(1, Math.round(width * ratio));
    canvas.height = Math.round(height * ratio);
    canvas.style.width = `${width}px`;
    canvas.style.height = `${height}px`;
    const context = canvas.getContext("2d");
    if (!context) return;
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    context.clearRect(0, 0, width, height);
    const barWidth = Math.max(1, width / peaks.length);
    const mid = height / 2;
    for (let index = 0; index < peaks.length; index += 1) {
      const peak = peaks[index];
      const barHeight = Math.max(1, peak * (height - 8));
      const x = index * barWidth;
      context.fillStyle = `rgba(127, 201, 183, ${0.28 + peak * 0.6})`;
      context.fillRect(x, mid - barHeight / 2, Math.max(1, barWidth - 0.6), barHeight);
    }
  }, [peaks, width]);

  const playheadPct = durationMs > 0 ? Math.max(0, Math.min(100, (playheadMs / durationMs) * 100)) : 0;
  const ticks = useMemo(() => {
    const values: number[] = [];
    if (durationMs <= 0) return values;
    for (let ms = 0; ms <= durationMs; ms += 30_000) values.push(ms);
    return values;
  }, [durationMs]);

  const status = result?.status ?? "loading";
  const source = result && isReady(result) ? result.source : "";

  return (
    <div
      ref={containerRef}
      className="wb-audio-track"
      data-wb="audio-track"
      data-status={status}
      data-source={source}
      data-buckets={peaks?.length ?? 0}
      data-peak-max={peakStats.max.toFixed(4)}
      data-peak-sum={peakStats.sum.toFixed(3)}
      aria-label="音频波形"
    >
      <canvas ref={canvasRef} className="wb-wave-canvas" data-wb="wave-canvas" />
      <div className="wb-wave-ticks" aria-hidden="true">
        {ticks.map((ms) => (
          <span
            key={ms}
            className="wb-wave-tick"
            data-wb="wave-tick"
            data-ms={ms}
            style={{ left: `${(ms / durationMs) * 100}%` }}
          >
            {ms % 60_000 === 0 ? `${Math.floor(ms / 60_000)}:00` : ""}
          </span>
        ))}
      </div>
      <div className="wb-wave-spans">
        {sentences.map((sentence) => {
          const style = spanStyle(sentence.startMs, sentence.endMs, durationMs);
          if (!style) return null;
          return (
            <button
              type="button"
              key={`sentence-${sentence.uid}`}
              className={`wb-wave-span is-sentence${
                sentence.uid === currentSentenceUid ? " is-current" : ""
              }`}
              data-wb="wave-span"
              data-kind="sentence"
              data-uid={sentence.uid}
              data-start-ms={sentence.startMs ?? undefined}
              data-current={sentence.uid === currentSentenceUid ? "true" : undefined}
              style={style}
              aria-label={`跳到句 ${sentence.uid}`}
              onClick={() => {
                if (sentence.startMs !== null) onSeek(sentence.startMs);
              }}
            />
          );
        })}
        {chunks.map((chunk) => {
          const style = spanStyle(chunk.startMs, chunk.endMs, durationMs);
          if (!style) return null;
          return (
            <button
              type="button"
              key={`chunk-${chunk.uid}`}
              className="wb-wave-span is-chunk"
              data-wb="wave-span"
              data-kind="chunk"
              data-uid={chunk.uid}
              data-start-ms={chunk.startMs ?? undefined}
              style={style}
              aria-label={`跳到语块 ${chunk.uid}`}
              onClick={() => {
                if (chunk.startMs !== null) onSeek(chunk.startMs);
              }}
            />
          );
        })}
      </div>
      <span
        className="wb-wave-playhead"
        data-wb="wave-playhead"
        data-ms={Math.round(playheadMs)}
        style={{ left: `${playheadPct}%` }}
      />
      {status === "unavailable" && (
        <span className="wb-wave-status" data-wb="waveform-unavailable">
          波形不可用
        </span>
      )}
      {status === "loading" && (
        <span className="wb-wave-status" data-wb="waveform-loading">
          波形载入中…
        </span>
      )}
    </div>
  );
}
