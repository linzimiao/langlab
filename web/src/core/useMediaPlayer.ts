import { useCallback, useEffect, useRef, useState } from "react";
import type { Level } from "./types";
import { clamp } from "./lib";

export interface LoopRange {
  unitId: string;
  label: string;
  level: Level;
  start: number;
  end: number;
}

interface Options {
  videoUrl: string | null;
  audioUrl: string | null;
  fallbackDuration: number;
  onLoop?: (loop: LoopRange, count: number) => void;
}

export type MediaSource = "video" | "audio";

export function useMediaPlayer({ videoUrl, audioUrl, fallbackDuration, onLoop }: Options) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [boundMedia, setBoundMedia] = useState(0);
  const attachVideo = useCallback((node: HTMLVideoElement | null) => {
    videoRef.current = node;
    if (node) setBoundMedia((value) => value + 1);
  }, []);
  const attachAudio = useCallback((node: HTMLAudioElement | null) => {
    audioRef.current = node;
    if (node) setBoundMedia((value) => value + 1);
  }, []);
  const activeRef = () => (source === "video" ? videoRef.current : audioRef.current);

  const [source, setSourceState] = useState<MediaSource>("video");
  const userPickedSource = useRef(false);
  const [playing, setPlaying] = useState(false);
  const [time, setTime] = useState(0);
  const [duration, setDuration] = useState(fallbackDuration);
  const [rate, setRateState] = useState(1);
  const [volume, setVolumeState] = useState(1);
  const [muted, setMutedState] = useState(false);
  const [loop, setLoopState] = useState<LoopRange | null>(null);
  const [loopEnabled, setLoopEnabledState] = useState(true);
  const [loopCount, setLoopCount] = useState(0);

  const playingRef = useRef(false);
  const timeRef = useRef(0);
  const loopRef = useRef<LoopRange | null>(null);
  const loopEnabledRef = useRef(true);
  const loopCountRef = useRef(0);
  const rateRef = useRef(1);
  const volumeRef = useRef(1);
  const mutedRef = useRef(false);
  const onLoopRef = useRef(onLoop);
  onLoopRef.current = onLoop;

  useEffect(() => {
    if (userPickedSource.current) return;
    setSourceState(videoUrl ? "video" : "audio");
  }, [videoUrl]);

  useEffect(() => {
    const element = activeRef();
    if (!element) return;
    const wasPlaying = playingRef.current;
    let frame = 0;
    let lastPaint = 0;
    let restored = false;

    const restore = () => {
      if (restored) return;
      restored = true;
      setDuration(element.duration || fallbackDuration);
      if (Number.isFinite(timeRef.current) && timeRef.current > 0) {
        element.currentTime = Math.min(timeRef.current, element.duration || fallbackDuration);
      }
      element.playbackRate = rateRef.current;
      element.volume = volumeRef.current;
      element.muted = mutedRef.current;
      if (wasPlaying) void element.play().catch(() => undefined);
    };

    const onLoadedMetadata = () => restore();
    const onPlay = () => {
      playingRef.current = true;
      setPlaying(true);
    };
    const onPause = () => {
      playingRef.current = false;
      setPlaying(false);
    };
    const onEnded = () => {
      playingRef.current = false;
      setPlaying(false);
      const activeLoop = loopRef.current;
      if (activeLoop && loopEnabledRef.current) {
        element.currentTime = activeLoop.start;
        void element.play().catch(() => undefined);
      }
    };

    const tick = (timestamp: number) => {
      const current = element.currentTime;
      if (Math.abs(current - timeRef.current) > 0.008) {
        timeRef.current = current;
        if (timestamp - lastPaint > 33) {
          lastPaint = timestamp;
          setTime(current);
        }
      }
      const activeLoop = loopRef.current;
      if (loopEnabledRef.current && activeLoop && current >= activeLoop.end - 0.04) {
        element.currentTime = activeLoop.start;
        timeRef.current = activeLoop.start;
        loopCountRef.current += 1;
        setLoopCount(loopCountRef.current);
        setTime(activeLoop.start);
        onLoopRef.current?.(activeLoop, loopCountRef.current);
      }
      frame = requestAnimationFrame(tick);
    };

    element.addEventListener("loadedmetadata", onLoadedMetadata);
    element.addEventListener("play", onPlay);
    element.addEventListener("pause", onPause);
    element.addEventListener("ended", onEnded);
    if (element.readyState >= 1) restore();
    frame = requestAnimationFrame(tick);

    return () => {
      cancelAnimationFrame(frame);
      element.removeEventListener("loadedmetadata", onLoadedMetadata);
      element.removeEventListener("play", onPlay);
      element.removeEventListener("pause", onPause);
      element.removeEventListener("ended", onEnded);
      element.pause();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [source, videoUrl, audioUrl, boundMedia]);

  const play = useCallback(async () => {
    const element = activeRef();
    if (!element) return;
    try {
      await element.play();
    } catch {
      /* autoplay may be blocked until the first user gesture */
    }
  }, [source]);

  const pause = useCallback(() => {
    activeRef()?.pause();
  }, [source]);

  const toggle = useCallback(() => {
    if (playingRef.current) pause();
    else void play();
  }, [pause, play]);

  const seek = useCallback(
    (seconds: number, options?: { play?: boolean; loop?: LoopRange | null }) => {
      const element = activeRef();
      const limit = element?.duration || duration || fallbackDuration;
      const target = clamp(seconds, 0, Math.max(0, limit));
      if (element) element.currentTime = target;
      timeRef.current = target;
      setTime(target);
      if (options && options.loop !== undefined) {
        loopRef.current = options.loop;
        setLoopState(options.loop);
        loopCountRef.current = 0;
        setLoopCount(0);
      }
      if (options?.play) void play();
    },
    [duration, fallbackDuration, play, source],
  );

  const setRate = useCallback(
    (value: number) => {
      const next = clamp(value, 0.25, 4);
      rateRef.current = next;
      setRateState(next);
      const element = activeRef();
      if (element) element.playbackRate = next;
    },
    [source],
  );

  const setVolume = useCallback(
    (value: number) => {
      const next = clamp(value, 0, 1);
      volumeRef.current = next;
      setVolumeState(next);
      mutedRef.current = false;
      setMutedState(false);
      const element = activeRef();
      if (element) {
        element.volume = next;
        element.muted = false;
      }
    },
    [source],
  );

  const toggleMute = useCallback(() => {
    const next = !mutedRef.current;
    mutedRef.current = next;
    setMutedState(next);
    const element = activeRef();
    if (element) element.muted = next;
  }, [source]);

  const seekBy = useCallback(
    (delta: number, options?: { play?: boolean; loop?: LoopRange | null }) => {
      const element = activeRef();
      const current = element?.currentTime ?? timeRef.current;
      seek(current + delta, options);
    },
    [seek, source],
  );

  const armLoop = useCallback(
    (range: LoopRange) => {
      loopRef.current = range;
      loopEnabledRef.current = true;
      loopCountRef.current = 0;
      setLoopState(range);
      setLoopEnabledState(true);
      setLoopCount(0);
    },
    [],
  );

  const clearLoop = useCallback(() => {
    loopRef.current = null;
    setLoopState(null);
    setLoopCount(0);
  }, []);

  const setLoopEnabled = useCallback((enabled: boolean) => {
    loopEnabledRef.current = enabled;
    setLoopEnabledState(enabled);
    if (!enabled) {
      loopRef.current = null;
      setLoopState(null);
    }
  }, []);

  const switchSource = useCallback(
    (next: MediaSource) => {
      if (next === source) return;
      if (next === "video" && !videoUrl) return;
      if (next === "audio" && !audioUrl) return;
      userPickedSource.current = true;
      const wasPlaying = playingRef.current;
      activeRef()?.pause();
      playingRef.current = wasPlaying;
      setSourceState(next);
    },
    [audioUrl, source, videoUrl],
  );

  return {
    videoRef: attachVideo,
    audioRef: attachAudio,
    source,
    switchSource,
    playing,
    time,
    duration,
    rate,
    volume,
    muted,
    loop,
    loopEnabled,
    loopCount,
    play,
    pause,
    toggle,
    seek,
    seekBy,
    setRate,
    setVolume,
    toggleMute,
    armLoop,
    clearLoop,
    setLoopEnabled,
  };
}
