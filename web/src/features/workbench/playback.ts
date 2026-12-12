import { useSyncExternalStore } from "react";
import {
  DEFAULT_CALIBRATION,
  toContentTime,
  toMediaTime,
  type TimingCalibration,
} from "./calibration";
import type { LoopState, PlaybackSnapshot } from "./types";

type Listener = () => void;

export type PlaybackEventType = "play" | "pause" | "seek" | "rate" | "loop";

export interface PlaybackEvent {
  type: PlaybackEventType;
  playheadMs: number;
  rate: number;
  loop: LoopState | null;
}

const LOOP_TAIL_MS = 40;

/**
 * Single playback controller for the whole workbench. Exactly one media
 * element (video or audio) is attached; stage, subtitles and canvas all
 * subscribe to it.
 */
export class PlaybackController {
  private element: HTMLMediaElement | null = null;
  private listeners = new Set<Listener>();
  private eventListeners = new Set<(event: PlaybackEvent) => void>();
  private frame = 0;
  private lastNotify = 0;
  private pendingSeek: number | null = null;
  private calibration: TimingCalibration = DEFAULT_CALIBRATION;
  private snapshot: PlaybackSnapshot = {
    playheadMs: 0,
    playing: false,
    rate: 1,
    loop: null,
    follow: true,
    durationMs: 0,
    ready: false,
  };

  subscribe = (listener: Listener): (() => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };

  subscribeEvent = (listener: (event: PlaybackEvent) => void): (() => void) => {
    this.eventListeners.add(listener);
    return () => {
      this.eventListeners.delete(listener);
    };
  };

  getSnapshot = (): PlaybackSnapshot => this.snapshot;

  private emit(patch: Partial<PlaybackSnapshot>) {
    let changed = false;
    for (const key of Object.keys(patch) as Array<keyof PlaybackSnapshot>) {
      if (patch[key] !== this.snapshot[key]) changed = true;
    }
    if (!changed) return;
    this.snapshot = { ...this.snapshot, ...patch };
    for (const listener of this.listeners) listener();
  }

  private dispatch(type: PlaybackEventType) {
    const event: PlaybackEvent = {
      type,
      playheadMs: this.snapshot.playheadMs,
      rate: this.snapshot.rate,
      loop: this.snapshot.loop,
    };
    for (const listener of this.eventListeners) listener(event);
  }

  attach(element: HTMLMediaElement | null) {
    if (this.element === element) return;
    const previous = this.element;
    const switchTime = this.snapshot.playheadMs;
    const resumePlaying = Boolean(previous && this.snapshot.playing);
    if (previous) {
      previous.pause();
      this.unbind(previous);
    }
    this.element = element;
    if (!element) {
      this.emit({ playing: false });
      return;
    }
    element.playbackRate = this.snapshot.rate;
    this.bind(element);
    // The master clock survives an element swap: land on the same content
    // time before resuming, so video/audio toggles never drift.
    const target = previous ? switchTime : this.snapshot.playheadMs;
    if (element.readyState > 0) {
      try {
        element.currentTime = toMediaTime(target, this.calibration) / 1000;
      } catch {
        this.pendingSeek = target;
      }
    } else {
      this.pendingSeek = target;
    }
    this.sync();
    this.startTicking();
    if (resumePlaying) void this.play();
  }

  private bind(element: HTMLMediaElement) {
    element.addEventListener("loadedmetadata", this.onLoaded);
    element.addEventListener("durationchange", this.onLoaded);
    element.addEventListener("timeupdate", this.sync);
    element.addEventListener("play", this.sync);
    element.addEventListener("pause", this.sync);
    element.addEventListener("ended", this.sync);
    element.addEventListener("seeking", this.sync);
  }

  private unbind(element: HTMLMediaElement) {
    element.removeEventListener("loadedmetadata", this.onLoaded);
    element.removeEventListener("durationchange", this.onLoaded);
    element.removeEventListener("timeupdate", this.sync);
    element.removeEventListener("play", this.sync);
    element.removeEventListener("pause", this.sync);
    element.removeEventListener("ended", this.sync);
    element.removeEventListener("seeking", this.sync);
  }

  private onLoaded = () => {
    this.sync();
    if (this.pendingSeek !== null && this.element) {
      const target = this.pendingSeek;
      this.pendingSeek = null;
      try {
        this.element.currentTime = toMediaTime(target, this.calibration) / 1000;
      } catch {
        // metadata still settling; the next loadedmetadata retries
        this.pendingSeek = target;
      }
    }
  };

  detach() {
    const element = this.element;
    if (element) this.unbind(element);
    this.element = null;
    this.cancelFrame();
    this.emit({ playing: false });
  }

  private sync = () => {
    const element = this.element;
    if (!element) return;
    const durationMs = Number.isFinite(element.duration)
      ? Math.max(0, Math.round(toContentTime(element.duration * 1000, this.calibration)))
      : 0;
    this.emit({
      playheadMs: Math.round(toContentTime(element.currentTime * 1000, this.calibration)),
      playing: !element.paused && !element.ended,
      durationMs,
      ready: element.readyState > 0,
    });
  };

  private requestFrame(callback: FrameRequestCallback): number {
    if (typeof requestAnimationFrame !== "function") return 0;
    return requestAnimationFrame(callback);
  }

  private cancelFrame() {
    if (typeof cancelAnimationFrame !== "function") return;
    cancelAnimationFrame(this.frame);
  }

  private startTicking() {
    this.cancelFrame();
    if (typeof requestAnimationFrame !== "function") return;
    const tick = (now: number) => {
      const element = this.element;
      if (element && !element.paused && !element.ended) {
        const mediaMs = element.currentTime * 1000;
        const loop = this.snapshot.loop;
        if (loop && mediaMs >= toMediaTime(loop.endMs, this.calibration) - LOOP_TAIL_MS) {
          element.currentTime = toMediaTime(loop.startMs, this.calibration) / 1000;
        }
        if (now - this.lastNotify > 40) {
          this.lastNotify = now;
          this.emit({
            playheadMs: Math.round(
              toContentTime(element.currentTime * 1000, this.calibration),
            ),
            playing: true,
          });
        }
      }
      this.frame = this.requestFrame(tick);
    };
    this.frame = this.requestFrame(tick);
  }

  async play() {
    const element = this.element;
    if (!element) return;
    try {
      await element.play();
      this.sync();
    } catch {
      this.sync();
    }
    this.dispatch("play");
  }

  pause() {
    this.element?.pause();
    this.sync();
    this.dispatch("pause");
  }

  toggle() {
    if (this.snapshot.playing) this.pause();
    else void this.play();
  }

  seek(ms: number) {
    const target = Math.max(0, Math.round(ms));
    const element = this.element;
    this.emit({ playheadMs: target });
    if (!element) {
      this.pendingSeek = target;
      this.dispatch("seek");
      return;
    }
    const mediaTarget = toMediaTime(target, this.calibration);
    if (element.readyState === 0) {
      this.pendingSeek = target;
      try {
        element.currentTime = mediaTarget / 1000;
      } catch {
        // retried on loadedmetadata
      }
      this.dispatch("seek");
      return;
    }
    const durationMs = Number.isFinite(element.duration)
      ? toContentTime(element.duration * 1000, this.calibration)
      : target;
    const bounded = Math.min(Math.max(0, target), Math.max(0, durationMs));
    this.emit({ playheadMs: bounded });
    element.currentTime = toMediaTime(bounded, this.calibration) / 1000;
    this.dispatch("seek");
  }

  seekBy(deltaMs: number) {
    this.seek(this.snapshot.playheadMs + deltaMs);
  }

  setCalibration(calibration: TimingCalibration) {
    this.calibration = calibration;
    this.sync();
  }

  setRate(rate: number) {
    if (this.element) this.element.playbackRate = rate;
    this.emit({ rate });
    this.dispatch("rate");
  }

  setLoop(loop: LoopState | null) {
    this.emit({ loop });
    this.dispatch("loop");
  }

  setFollow(follow: boolean) {
    if (this.snapshot.follow !== follow) this.emit({ follow });
  }

  bindRemote(playheadMs: number, follow: boolean, rate: number) {
    this.emit({ playheadMs, follow, rate });
    this.pendingSeek = playheadMs;
    if (this.element) {
      this.element.playbackRate = rate;
      if (this.element.readyState > 0) {
        this.element.currentTime = toMediaTime(playheadMs, this.calibration) / 1000;
        this.pendingSeek = null;
      }
    }
  }
}

export function usePlayback(controller: PlaybackController): PlaybackSnapshot {
  return useSyncExternalStore(controller.subscribe, controller.getSnapshot, controller.getSnapshot);
}
