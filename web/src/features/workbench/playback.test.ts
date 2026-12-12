import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PlaybackController } from "./playback";

type Handler = EventListenerOrEventListenerObject;

class FakeMediaElement {
  currentTime = 0;
  duration = 10;
  paused = true;
  ended = false;
  readyState = 4;
  playbackRate = 1;
  playCalls = 0;
  pauseCalls = 0;
  private handlers = new Map<string, Set<Handler>>();

  addEventListener(type: string, handler: Handler | null) {
    if (!handler) return;
    const set = this.handlers.get(type) ?? new Set<Handler>();
    set.add(handler);
    this.handlers.set(type, set);
  }

  removeEventListener(type: string, handler: Handler | null) {
    if (!handler) return;
    this.handlers.get(type)?.delete(handler);
  }

  dispatch(type: string) {
    const event = { type, target: this } as unknown as Event;
    for (const handler of this.handlers.get(type) ?? []) {
      if (typeof handler === "function") handler(event);
      else handler.handleEvent(event);
    }
  }

  async play() {
    this.playCalls += 1;
    this.paused = false;
    this.ended = false;
    this.dispatch("play");
  }

  pause() {
    this.pauseCalls += 1;
    if (!this.paused) {
      this.paused = true;
      this.dispatch("pause");
    }
  }
}

function media(overrides: Partial<FakeMediaElement> = {}): FakeMediaElement {
  const element = new FakeMediaElement();
  Object.assign(element, overrides);
  return element;
}

function asElement(element: FakeMediaElement): HTMLMediaElement {
  return element as unknown as HTMLMediaElement;
}

let frames: FrameRequestCallback[] = [];

describe("PlaybackController", () => {
  beforeEach(() => {
    vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => {
      frames.push(callback);
      return frames.length;
    });
    vi.stubGlobal("cancelAnimationFrame", () => undefined);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    frames = [];
  });


  it("attaches video and audio elements as the single master clock", async () => {
    const controller = new PlaybackController();
    const video = media();
    controller.attach(asElement(video));
    video.currentTime = 3.25;
    video.dispatch("timeupdate");
    expect(controller.getSnapshot().playheadMs).toBe(3250);

    video.paused = false;
    video.dispatch("play");
    expect(controller.getSnapshot().playing).toBe(true);

    const audio = media();
    controller.attach(asElement(audio));
    await Promise.resolve();
    await Promise.resolve();

    expect(video.paused).toBe(true);
    expect(audio.currentTime).toBe(3.25);
    expect(audio.playCalls).toBe(1);
    expect(controller.getSnapshot().playheadMs).toBe(3250);
    expect(controller.getSnapshot().playing).toBe(true);
  });

  it("seeks through the controller and emits one seek event", () => {
    const controller = new PlaybackController();
    const element = media();
    controller.attach(asElement(element));
    const events: string[] = [];
    controller.subscribeEvent((event) => events.push(event.type));

    controller.seek(1234);
    expect(element.currentTime).toBe(1.234);
    expect(controller.getSnapshot().playheadMs).toBe(1234);
    expect(events).toEqual(["seek"]);
  });

  it("keeps a pending seek until metadata is ready", () => {
    const controller = new PlaybackController();
    const element = media({ readyState: 0 });
    controller.attach(asElement(element));
    controller.seek(5000);
    expect(controller.getSnapshot().playheadMs).toBe(5000);
    element.readyState = 4;
    element.dispatch("loadedmetadata");
    expect(element.currentTime).toBe(5);
  });

  it("deduplicates identical media events", () => {
    const controller = new PlaybackController();
    const element = media();
    let notified = 0;
    controller.subscribe(() => {
      notified += 1;
    });
    controller.attach(asElement(element));
    notified = 0;

    element.dispatch("timeupdate");
    element.dispatch("timeupdate");
    element.dispatch("seeking");
    expect(notified).toBe(0);

    element.currentTime = 1;
    element.dispatch("timeupdate");
    expect(notified).toBe(1);
  });

  it("wraps the loop at end minus 40ms", () => {
    const controller = new PlaybackController();
    const element = media({ paused: false });
    controller.attach(asElement(element));
    controller.setLoop({ startMs: 1000, endMs: 5000 });
    element.currentTime = 4.96;
    frames[frames.length - 1](100);
    expect(element.currentTime).toBe(1);
    expect(controller.getSnapshot().playheadMs).toBe(1000);
  });

  it("does not wrap before the 40ms loop tail", () => {
    const controller = new PlaybackController();
    const element = media({ paused: false });
    controller.attach(asElement(element));
    controller.setLoop({ startMs: 1000, endMs: 5000 });
    element.currentTime = 4.95;
    frames[frames.length - 1](100);
    expect(element.currentTime).toBe(4.95);
  });

  it("emits play/pause/seek/rate/loop once per controller call", async () => {
    const controller = new PlaybackController();
    const element = media();
    controller.attach(asElement(element));
    const events: string[] = [];
    controller.subscribeEvent((event) => events.push(event.type));

    await controller.play();
    controller.pause();
    controller.seek(1500);
    controller.setRate(1.25);
    controller.setLoop({ startMs: 0, endMs: 2000 });
    controller.setLoop(null);

    expect(events).toEqual(["play", "pause", "seek", "rate", "loop", "loop"]);
    expect(element.playbackRate).toBe(1.25);
    expect(controller.getSnapshot().loop).toBeNull();
  });

  it("maps content time through calibration for snapshots and seeks", () => {
    const controller = new PlaybackController();
    const element = media();
    controller.attach(asElement(element));
    controller.setCalibration({ offsetMs: 120, scale: 1 });

    element.currentTime = 1;
    element.dispatch("timeupdate");
    expect(controller.getSnapshot().playheadMs).toBe(1120);

    controller.seek(1120);
    expect(element.currentTime).toBe(1);
    expect(controller.getSnapshot().playheadMs).toBe(1120);
  });

  it("applies calibration to loop boundaries", () => {
    const controller = new PlaybackController();
    const element = media({ paused: false });
    controller.attach(asElement(element));
    controller.setCalibration({ offsetMs: 120, scale: 1 });
    controller.setLoop({ startMs: 1120, endMs: 2120 });

    element.currentTime = 2.0;
    frames[frames.length - 1](100);
    expect(element.currentTime).toBe(1);
    expect(controller.getSnapshot().playheadMs).toBe(1120);
  });
});
