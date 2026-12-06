// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Cue, PlayerData } from "../../core/types";
import type { useMediaPlayer } from "../../core/useMediaPlayer";
import { MediaStage } from "./MediaStage";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let container: HTMLDivElement | null = null;
let root: Root | null = null;

const cue = {
  id: "cue-1",
  idx: 0,
  utterance_id: "u-1",
  speaker: "A",
  speaker_color: null,
  start: 1,
  end: 3.5,
  text: "Hello world",
  spoken_text: "Hello world",
  words: [
    { id: "w-1", surface: "Hello", start: 1, end: 1.4 },
    { id: "w-2", surface: "world", start: 1.5, end: 2.2 },
  ],
  phenomena: [],
} as unknown as Cue;

const data = {
  segment: {},
  media: { video_url: "/media/demo.mp4", audio_url: null, poster_url: null, demo_video: false, license_status: "demo" },
  playback: {},
  levels: {},
  cues: [cue],
  units: [],
  preview: null,
  generated_at: "",
} as unknown as PlayerData;

function makePlayer(overrides: Record<string, unknown> = {}): ReturnType<typeof useMediaPlayer> {
  return {
    source: "video",
    videoRef: vi.fn(),
    audioRef: vi.fn(),
    playing: false,
    time: 1.2,
    duration: 30,
    rate: 1,
    volume: 1,
    muted: false,
    loop: null,
    loopEnabled: true,
    loopCount: 0,
    setVolume: vi.fn(),
    toggleMute: vi.fn(),
    seekBy: vi.fn(),
    ...overrides,
  } as unknown as ReturnType<typeof useMediaPlayer>;
}

function renderStage(overrides: Record<string, unknown> = {}) {
  const handlers = {
    onCaptionsToggle: vi.fn(),
    onToggle: vi.fn(),
    onScrubStart: vi.fn(),
    onScrub: vi.fn(),
    onScrubEnd: vi.fn(),
    onRate: vi.fn(),
    onSource: vi.fn(),
    onLoopToggle: vi.fn(),
    onClearLoop: vi.fn(),
    onSeekCue: vi.fn(),
    onSeekWord: vi.fn(),
  };
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  act(() =>
    root!.render(
      <MediaStage
        data={data}
        player={makePlayer()}
        activeCue={cue}
        subtitle={{ primary: "Hello world", secondary: null }}
        subtitleLabel="Hello world"
        captionsVisible
        {...handlers}
        {...overrides}
      />,
    ),
  );
  return handlers;
}

afterEach(() => {
  if (root) act(() => root?.unmount());
  root = null;
  container?.remove();
  container = null;
});

describe("MediaStage subtitle overlay", () => {
  it("seeks to a cue when the subtitle label is clicked", () => {
    const handlers = renderStage();
    const label = container?.querySelector<HTMLButtonElement>(".stage-subtitle-label");
    if (!label) throw new Error("missing subtitle label");
    act(() => label.click());
    expect(handlers.onSeekCue).toHaveBeenCalledWith(cue);
  });

  it("seeks to the clicked word token", () => {
    const handlers = renderStage();
    const tokens = container?.querySelectorAll<HTMLButtonElement>(".stage-subtitle-token");
    expect(tokens).toHaveLength(2);
    act(() => tokens?.[1].click());
    expect(handlers.onSeekWord).toHaveBeenCalledWith(cue, "w-2", 1.5, 2.2, "world");
  });

  it("hides the overlay when captions are off", () => {
    renderStage({ captionsVisible: false });
    expect(container?.querySelector(".stage-subtitle")).toBeNull();
  });

  it("toggles captions from the shared control bar", () => {
    const handlers = renderStage();
    const captions = container?.querySelector<HTMLButtonElement>('button[aria-label="关闭字幕"]');
    if (!captions) throw new Error("missing captions button");
    act(() => captions.click());
    expect(handlers.onCaptionsToggle).toHaveBeenCalledTimes(1);
  });
});
