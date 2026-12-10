import { useSyncExternalStore } from "react";
import type { LoopState, PlaybackSnapshot } from "./types";

type Listener = () => void;

/**
 * Single playback controller for the whole workbench. Exactly one media
 * element is attached; stage, subtitles and canvas all subscribe to it.
 */
export class PlaybackController {
  private element: HTMLVideoElement | null = null;
  private listeners = new Set<Listener>();
  private frame = 0;
  private lastNotify = 0;
  private pendingSeek: number | null = null;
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

  getSnapshot = (): PlaybackSnapshot => this.snapshot;

  private emit(patch: Partial<PlaybackSnapshot>) {
    this.snapshot = { ...this.snapshot, ...patch };
    for (const listener of this.listeners) listener();
  }

  attach(element: HTMLVideoElement | null) {
    if (this.element === element) return;
    this.detach();
    this.element = element;
    if (!element) return;
    element.playbackRate = this.snapshot.rate;
    element.addEventListener("loadedmetadata", this.onLoaded);
    element.addEventListener("durationchange", this.onLoaded);
    element.addEventListener("timeupdate", this.sync);
    element.addEventListener("play", this.sync);
    element.addEventListener("pause", this.sync);
    element.addEventListener("ended", this.sync);
    element.addEventListener("seeking", this.sync);
    this.onLoaded();
    this.startTicking();
  }

  private onLoaded = () => {
    this.sync();
    if (this.pendingSeek !== null && this.element) {
      const target = this.pendingSeek;
      this.pendingSeek = null;
      try {
        this.element.currentTime = target / 1000;
      } catch {
        // metadata still settling; the next loadedmetadata retries
        this.pendingSeek = target;
      }
    }
  };

  detach() {
    const element = this.element;
    if (element) {
      element.removeEventListener("loadedmetadata", this.onLoaded);
      element.removeEventListener("durationchange", this.onLoaded);
      element.removeEventListener("timeupdate", this.sync);
      element.removeEventListener("play", this.sync);
      element.removeEventListener("pause", this.sync);
      element.removeEventListener("ended", this.sync);
      element.removeEventListener("seeking", this.sync);
    }
    this.element = null;
    cancelAnimationFrame(this.frame);
  }

  private sync = () => {
    const element = this.element;
    if (!element) return;
    const durationMs = Number.isFinite(element.duration) ? Math.round(element.duration * 1000) : 0;
    this.emit({
      playheadMs: Math.round(element.currentTime * 1000),
      playing: !element.paused && !element.ended,
      durationMs,
      ready: element.readyState > 0,
    });
  };

  private startTicking() {
    cancelAnimationFrame(this.frame);
    const tick = (now: number) => {
      const element = this.element;
      if (element && !element.paused) {
        let ms = element.currentTime * 1000;
        const loop = this.snapshot.loop;
        if (loop && element.currentTime * 1000 >= loop.endMs - 20) {
          element.currentTime = loop.startMs / 1000;
          ms = loop.startMs;
        }
        if (now - this.lastNotify > 60) {
          this.lastNotify = now;
          this.emit({ playheadMs: Math.round(ms), playing: true });
        }
      }
      this.frame = requestAnimationFrame(tick);
    };
    this.frame = requestAnimationFrame(tick);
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
  }

  pause() {
    this.element?.pause();
    this.sync();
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
      return;
    }
    if (element.readyState === 0) {
      this.pendingSeek = target;
      try {
        element.currentTime = target / 1000;
      } catch {
        // retried on loadedmetadata
      }
      return;
    }
    const durationMs = Number.isFinite(element.duration) ? element.duration * 1000 : target;
    element.currentTime = Math.min(target, Math.max(0, durationMs)) / 1000;
  }

  seekBy(deltaMs: number) {
    this.seek(this.snapshot.playheadMs + deltaMs);
  }

  setRate(rate: number) {
    if (this.element) this.element.playbackRate = rate;
    this.emit({ rate });
  }

  setLoop(loop: LoopState | null) {
    this.emit({ loop });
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
        this.element.currentTime = playheadMs / 1000;
        this.pendingSeek = null;
      }
    }
  }
}

export function usePlayback(controller: PlaybackController): PlaybackSnapshot {
  return useSyncExternalStore(controller.subscribe, controller.getSnapshot, controller.getSnapshot);
}
