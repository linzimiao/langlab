import { useCallback, useEffect, useRef, useState } from "react";

interface Options {
  url: string | null;
  startMs: number;
  endMs: number;
}

export type ClipPlayerState = "idle" | "loading" | "ready" | "error";

/**
 * Plays a bounded audio region, optionally time-reversed, with an A-B loop.
 * Web Audio is used because HTMLAudioElement cannot play a reversed buffer.
 */
export function useClipPlayer({ url, startMs, endMs }: Options) {
  const [state, setState] = useState<ClipPlayerState>("idle");
  const [error, setError] = useState<string | null>(null);
  const [playing, setPlaying] = useState(false);
  const [loop, setLoopState] = useState(true);
  const [rate, setRateState] = useState(1);
  const [position, setPosition] = useState(0);

  const contextRef = useRef<AudioContext | null>(null);
  const bufferRef = useRef<AudioBuffer | null>(null);
  const sourceRef = useRef<AudioBufferSourceNode | null>(null);
  const frameRef = useRef(0);
  const startedAtRef = useRef(0);
  const rateRef = useRef(1);
  const durationRef = useRef(Math.max(0.01, (endMs - startMs) / 1000));
  const loopRef = useRef(true);
  const reverseRef = useRef(false);
  const playingRef = useRef(false);

  durationRef.current = Math.max(0.01, (endMs - startMs) / 1000);
  rateRef.current = rate;
  loopRef.current = loop;

  const ensureContext = useCallback(() => {
    if (!contextRef.current) contextRef.current = new AudioContext();
    return contextRef.current;
  }, []);

  const stop = useCallback(() => {
    cancelAnimationFrame(frameRef.current);
    const source = sourceRef.current;
    sourceRef.current = null;
    if (source) {
      source.onended = null;
      try {
        source.stop();
      } catch {
        /* already stopped */
      }
      source.disconnect();
    }
    playingRef.current = false;
    setPlaying(false);
    setPosition(0);
  }, []);

  useEffect(() => {
    stop();
    bufferRef.current = null;
    setState(url ? "loading" : "idle");
    setError(null);
    if (!url) return;
    let cancelled = false;
    const context = ensureContext();
    void fetch(url)
      .then((response) => {
        if (!response.ok) throw new Error(`音频加载失败（${response.status}）`);
        return response.arrayBuffer();
      })
      .then((bytes) => context.decodeAudioData(bytes))
      .then((buffer) => {
        if (cancelled) return;
        bufferRef.current = buffer;
        setState("ready");
      })
      .catch((cause: unknown) => {
        if (cancelled) return;
        setState("error");
        setError(cause instanceof Error ? cause.message : "音频解码失败");
      });
    return () => {
      cancelled = true;
    };
  }, [url, ensureContext, stop]);

  useEffect(() => () => {
    stop();
    void contextRef.current?.close();
    contextRef.current = null;
  }, [stop]);

  const runProgress = useCallback(() => {
    const context = contextRef.current;
    if (!context || !playingRef.current) return;
    const elapsed = Math.max(0, (context.currentTime - startedAtRef.current) * rateRef.current);
    const duration = durationRef.current;
    setPosition(loopRef.current ? elapsed % duration : Math.min(duration, elapsed));
    frameRef.current = requestAnimationFrame(runProgress);
  }, []);

  const play = useCallback(
    async (reversed: boolean, nextRate = rateRef.current, nextLoop = loopRef.current) => {
      const buffer = bufferRef.current;
      if (!buffer) return;
      const context = ensureContext();
      if (context.state === "suspended") await context.resume();
      stop();
      reverseRef.current = reversed;
      const source = buffer.getChannelData(0);
      const from = Math.max(0, Math.min(source.length, Math.round((startMs / 1000) * buffer.sampleRate)));
      const to = Math.max(from + 1, Math.min(source.length, Math.round((endMs / 1000) * buffer.sampleRate)));
      const region = context.createBuffer(1, to - from, buffer.sampleRate);
      const channel = region.getChannelData(0);
      channel.set(source.subarray(from, to));
      if (reversed) channel.reverse();
      const node = context.createBufferSource();
      node.buffer = region;
      node.playbackRate.value = Math.max(0.25, Math.min(reversed ? 1 : 2, nextRate));
      node.loop = nextLoop;
      node.loopStart = 0;
      node.loopEnd = region.duration;
      const gain = context.createGain();
      gain.gain.value = 0.9;
      node.connect(gain).connect(context.destination);
      node.onended = () => {
        if (sourceRef.current !== node) return;
        sourceRef.current = null;
        playingRef.current = false;
        setPlaying(false);
        setPosition(0);
      };
      sourceRef.current = node;
      playingRef.current = true;
      startedAtRef.current = context.currentTime;
      setPlaying(true);
      setPosition(0);
      node.start();
      cancelAnimationFrame(frameRef.current);
      frameRef.current = requestAnimationFrame(runProgress);
    },
    [ensureContext, endMs, runProgress, startMs, stop],
  );

  const setLoop = useCallback((enabled: boolean) => {
    loopRef.current = enabled;
    setLoopState(enabled);
    const source = sourceRef.current;
    if (source) source.loop = enabled;
  }, []);

  const setRate = useCallback((value: number) => {
    const clamped = Math.max(0.25, Math.min(reverseRef.current ? 1 : 2, value));
    rateRef.current = clamped;
    setRateState(clamped);
    const source = sourceRef.current;
    if (source) source.playbackRate.value = clamped;
  }, []);

  return {
    state,
    error,
    playing,
    loop,
    rate,
    position,
    duration: durationRef.current,
    play,
    stop,
    setLoop,
    setRate,
  };
}
