// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PlayerControls, type PlayerControlsProps } from "./PlayerControls";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let container: HTMLDivElement | null = null;
let root: Root | null = null;

function makePlayer(overrides: Record<string, unknown> = {}): PlayerControlsProps["player"] {
  return {
    duration: 60,
    time: 12,
    playing: false,
    rate: 1,
    volume: 0.8,
    muted: false,
    loopEnabled: true,
    loop: { unitId: "u1", label: "hello", level: "sentence", start: 5, end: 9 },
    loopCount: 2,
    setVolume: vi.fn(),
    toggleMute: vi.fn(),
    seekBy: vi.fn(),
    ...overrides,
  } as unknown as PlayerControlsProps["player"];
}

function renderControls(overrides: Partial<PlayerControlsProps> = {}) {
  const player = makePlayer();
  const props: PlayerControlsProps = {
    player,
    onToggle: vi.fn(),
    onNudge: vi.fn(),
    onScrub: vi.fn(),
    onScrubStart: vi.fn(),
    onScrubEnd: vi.fn(),
    onRate: vi.fn(),
    onLoopToggle: vi.fn(),
    onClearLoop: vi.fn(),
    captions: { visible: true, onToggle: vi.fn() },
    ...overrides,
  };
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  act(() => root!.render(<PlayerControls {...props} />));
  return { props, player, container };
}

function button(scope: HTMLElement, label: string): HTMLButtonElement {
  const found = scope.querySelector<HTMLButtonElement>(`button[aria-label="${label}"]`);
  if (!found) throw new Error(`missing button: ${label}`);
  return found;
}

function range(scope: HTMLElement, label: string): HTMLInputElement {
  const found = scope.querySelector<HTMLInputElement>(`input[aria-label="${label}"]`);
  if (!found) throw new Error(`missing range: ${label}`);
  return found;
}

function setRangeValue(input: HTMLInputElement, value: string): void {
  const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
  setter?.call(input, value);
  input.dispatchEvent(new Event("input", { bubbles: true }));
}

function keydown(key: string, target: EventTarget = window): KeyboardEvent {
  const event = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true });
  target.dispatchEvent(event);
  return event;
}

afterEach(() => {
  if (root) act(() => root?.unmount());
  root = null;
  container?.remove();
  container = null;
});

describe("PlayerControls transport", () => {
  it("wires play/pause and 5/10 second nudges", () => {
    const { props, container } = renderControls();

    act(() => button(container, "播放").click());
    expect(props.onToggle).toHaveBeenCalledTimes(1);

    act(() => button(container, "后退 10 秒").click());
    expect(props.onNudge).toHaveBeenCalledWith(-10);
    act(() => button(container, "后退 5 秒").click());
    expect(props.onNudge).toHaveBeenCalledWith(-5);
    act(() => button(container, "前进 5 秒").click());
    expect(props.onNudge).toHaveBeenLastCalledWith(5);
    act(() => button(container, "前进 10 秒").click());
    expect(props.onNudge).toHaveBeenLastCalledWith(10);
  });

  it("shows pause when playing", () => {
    const { container } = renderControls({ player: makePlayer({ playing: true }) });
    expect(button(container, "暂停")).toBeTruthy();
  });

  it("scrubs continuously and commits on pointer up", () => {
    const { props, player, container } = renderControls();
    const scrubber = range(container, "播放进度");

    act(() => {
      scrubber.dispatchEvent(new Event("pointerdown", { bubbles: true }));
      setRangeValue(scrubber, "20");
    });
    expect(props.onScrub).toHaveBeenCalledWith(20);

    (player as unknown as { time: number }).time = 20;
    act(() => root!.render(<PlayerControls {...props} />));
    act(() => scrubber.dispatchEvent(new Event("pointerup", { bubbles: true })));

    expect(props.onScrubStart).toHaveBeenCalledTimes(1);
    expect(props.onScrubEnd).toHaveBeenCalledWith(20);
  });

  it("changes rate, loop and captions", () => {
    const { props, container } = renderControls();
    const select = container.querySelector<HTMLSelectElement>('select[aria-label="播放速度"]');
    if (!select) throw new Error("missing rate select");
    const setter = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value")?.set;

    act(() => {
      setter?.call(select, "2");
      select.dispatchEvent(new Event("change", { bubbles: true }));
    });
    expect(props.onRate).toHaveBeenCalledWith(2);

    const loop = container.querySelector<HTMLInputElement>('.pc-loop input[type="checkbox"]');
    if (!loop) throw new Error("missing loop checkbox");
    act(() => loop.click());
    expect(props.onLoopToggle).toHaveBeenCalledWith(false);

    act(() => button(container, "关闭字幕").click());
    expect(props.captions?.onToggle).toHaveBeenCalledTimes(1);
    expect(button(container, "关闭字幕").getAttribute("aria-pressed")).toBe("true");
  });

  it("renders the armed loop chip and clears it", () => {
    const { props, container } = renderControls();
    const chip = container.querySelector(".pc-loop-chip");
    expect(chip?.textContent).toContain("A-B");
    expect(chip?.textContent).toContain("×2");

    act(() => button(container, "取消 A-B 循环").click());
    expect(props.onClearLoop).toHaveBeenCalledTimes(1);
  });

  it("mutes and adjusts volume", () => {
    const { player, container } = renderControls();
    act(() => button(container, "静音").click());
    expect(player.toggleMute).toHaveBeenCalledTimes(1);

    const volume = range(container, "音量");
    act(() => setRangeValue(volume, "0.35"));
    expect(player.setVolume).toHaveBeenCalledWith(0.35);
  });
});

describe("PlayerControls keyboard shortcuts", () => {
  it("toggles, nudges 5 seconds and adjusts volume", () => {
    const { props, player } = renderControls();

    act(() => keydown(" "));
    expect(props.onToggle).toHaveBeenCalledTimes(1);

    act(() => keydown("ArrowLeft"));
    expect(props.onNudge).toHaveBeenLastCalledWith(-5);
    act(() => keydown("ArrowRight"));
    expect(props.onNudge).toHaveBeenLastCalledWith(5);

    act(() => keydown("ArrowUp"));
    expect(player.setVolume).toHaveBeenLastCalledWith(0.9);
    act(() => keydown("ArrowDown"));
    expect((player.setVolume as ReturnType<typeof vi.fn>).mock.calls[1][0]).toBeCloseTo(0.7);
  });

  it("ignores form controls and space on buttons", () => {
    const { props, container } = renderControls();
    const select = container.querySelector<HTMLSelectElement>('select[aria-label="播放速度"]');
    if (!select) throw new Error("missing rate select");

    act(() => keydown("ArrowRight", select));
    expect(props.onNudge).not.toHaveBeenCalled();

    act(() => keydown(" ", button(container, "播放")));
    expect(props.onToggle).not.toHaveBeenCalled();
  });

  it("can be disabled", () => {
    const { props } = renderControls({ keyboard: false });
    act(() => keydown(" "));
    act(() => keydown("ArrowLeft"));
    expect(props.onToggle).not.toHaveBeenCalled();
    expect(props.onNudge).not.toHaveBeenCalled();
  });
});
