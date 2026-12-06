import { useCallback, useEffect, useRef, useState } from "react";
import { featuresFromBlob, type VoiceFeatures } from "./features";

export type RecorderStatus = "idle" | "requesting" | "recording" | "processing" | "ready" | "error";

export interface RecordingResult {
  blob: Blob;
  url: string;
  features: VoiceFeatures;
  durationMs: number;
}

const MAX_RECORD_MS = 15_000;

function pickMimeType(): string | undefined {
  if (typeof MediaRecorder === "undefined" || typeof MediaRecorder.isTypeSupported !== "function") {
    return undefined;
  }
  const candidates = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];
  return candidates.find((candidate) => MediaRecorder.isTypeSupported(candidate));
}

export function useRecorder() {
  const [status, setStatus] = useState<RecorderStatus>("idle");
  const [error, setError] = useState<string | null>(null);
  const [elapsedMs, setElapsedMs] = useState(0);
  const [result, setResult] = useState<RecordingResult | null>(null);

  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const timerRef = useRef(0);
  const startedAtRef = useRef(0);
  const resultRef = useRef<RecordingResult | null>(null);
  const stoppingRef = useRef(false);

  resultRef.current = result;

  const releaseStream = useCallback(() => {
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
  }, []);

  const clearTimer = useCallback(() => {
    window.clearInterval(timerRef.current);
    timerRef.current = 0;
  }, []);

  const discard = useCallback(() => {
    clearTimer();
    const recorder = recorderRef.current;
    recorderRef.current = null;
    stoppingRef.current = true;
    if (recorder && recorder.state !== "inactive") {
      try {
        recorder.stop();
      } catch {
        /* already stopped */
      }
    }
    releaseStream();
    if (resultRef.current) URL.revokeObjectURL(resultRef.current.url);
    setResult(null);
    setElapsedMs(0);
    setStatus("idle");
    setError(null);
  }, [clearTimer, releaseStream]);

  const stop = useCallback(() => {
    clearTimer();
    const recorder = recorderRef.current;
    if (!recorder || recorder.state === "inactive") return;
    setStatus("processing");
    try {
      recorder.stop();
    } catch {
      setStatus("error");
      setError("停止录音失败，请重试。");
    }
  }, [clearTimer]);

  const start = useCallback(async () => {
    if (status === "requesting" || status === "recording") return;
    if (resultRef.current) URL.revokeObjectURL(resultRef.current.url);
    setResult(null);
    setElapsedMs(0);
    setError(null);
    setStatus("requesting");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: false,
          noiseSuppression: false,
          autoGainControl: false,
        },
      });
      streamRef.current = stream;
      const mimeType = pickMimeType();
      const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
      recorderRef.current = recorder;
      chunksRef.current = [];
      stoppingRef.current = false;
      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) chunksRef.current.push(event.data);
      };
      recorder.onerror = () => {
        setStatus("error");
        setError("录音设备出错，请检查麦克风权限。");
        releaseStream();
      };
      recorder.onstop = () => {
        clearTimer();
        releaseStream();
        if (stoppingRef.current) return;
        stoppingRef.current = true;
        const blob = new Blob(chunksRef.current, { type: recorder.mimeType || "audio/webm" });
        if (blob.size === 0) {
          setStatus("error");
          setError("没有收到音频数据，请重新录制。");
          return;
        }
        setStatus("processing");
        void featuresFromBlob(blob)
          .then((features) => {
            const url = URL.createObjectURL(blob);
            const next: RecordingResult = {
              blob,
              url,
              features,
              durationMs: features.duration_ms,
            };
            setResult(next);
            setStatus("ready");
          })
          .catch((cause: unknown) => {
            setStatus("error");
            setError(cause instanceof Error ? cause.message : "音频解析失败，请重新录制。");
          });
      };
      recorder.start(200);
      startedAtRef.current = performance.now();
      setStatus("recording");
      timerRef.current = window.setInterval(() => {
        const elapsed = performance.now() - startedAtRef.current;
        setElapsedMs(Math.min(MAX_RECORD_MS, elapsed));
        if (elapsed >= MAX_RECORD_MS) stop();
      }, 200);
    } catch (cause: unknown) {
      releaseStream();
      setStatus("error");
      const message =
        cause instanceof DOMException && cause.name === "NotAllowedError"
          ? "麦克风权限被拒绝；允许浏览器访问麦克风后再试。"
          : "无法打开麦克风，请检查设备或浏览器权限。";
      setError(message);
    }
  }, [clearTimer, releaseStream, status, stop]);

  useEffect(
    () => () => {
      clearTimer();
      const recorder = recorderRef.current;
      if (recorder && recorder.state !== "inactive") {
        try {
          recorder.stop();
        } catch {
          /* already stopped */
        }
      }
      releaseStream();
      if (resultRef.current) URL.revokeObjectURL(resultRef.current.url);
    },
    [clearTimer, releaseStream],
  );

  return {
    status,
    error,
    elapsedMs,
    maxMs: MAX_RECORD_MS,
    result,
    start,
    stop,
    discard,
  };
}
