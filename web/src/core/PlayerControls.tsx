import { useEffect, type ReactNode, type RefObject } from "react";
import { formatTime, formatTimePrecise } from "./lib";
import type { useMediaPlayer } from "./useMediaPlayer";

const RATES = [0.25, 0.5, 0.75, 1, 1.25, 1.5, 1.75, 2, 3, 4];

type Player = ReturnType<typeof useMediaPlayer>;

export interface PlayerControlsProps {
  player: Player;
  onToggle: () => void;
  onNudge: (delta: number) => void;
  onScrub: (seconds: number) => void;
  onScrubStart?: () => void;
  onScrubEnd?: (seconds: number) => void;
  onRate: (rate: number) => void;
  onLoopToggle: (enabled: boolean) => void;
  onClearLoop: () => void;
  captions?: { visible: boolean; onToggle: () => void };
  fullscreenRef?: RefObject<HTMLElement | null>;
  extra?: ReactNode;
  keyboard?: boolean;
  compact?: boolean;
}

function Icon({ name }: { name: "play" | "pause" | "back10" | "back5" | "forward5" | "forward10" | "volume" | "muted" | "captions" | "fullscreen" | "close" }) {
  const paths: Record<string, JSX.Element> = {
    play: <path d="M8 5v14l11-7z" />,
    pause: <path d="M6 5h4v14H6zm8 0h4v14h-4z" />,
    back10: <path d="M12 5V2L7 6l5 4V7a5 5 0 1 1-5 5H5a7 7 0 1 0 7-7z" />,
    back5: <path d="M12 5V2L7 6l5 4V7a5 5 0 1 1-5 5H5a7 7 0 1 0 7-7z" />,
    forward5: <path d="M12 5V2l5 4-5 4V7a5 5 0 1 0 5 5h2a7 7 0 1 1-7-7z" />,
    forward10: <path d="M12 5V2l5 4-5 4V7a5 5 0 1 0 5 5h2a7 7 0 1 1-7-7z" />,
    volume: <path d="M4 9h3l4-4v14l-4-4H4V9zm12.5-1.5a6 6 0 0 1 0 9l-1.4-1.4a4 4 0 0 0 0-6.2l1.4-1.4zm2.8-2.8a10 10 0 0 1 0 14.6l-1.4-1.4a8 8 0 0 0 0-11.8l1.4-1.4z" />,
    muted: <path d="M4 9h3l4-4v14l-4-4H4V9zm13.6 1.4 1.4-1.4 1.4 1.4-1.4 1.4 1.4 1.4-1.4 1.4-1.4-1.4-1.4 1.4-1.4-1.4 1.4-1.4-1.4-1.4 1.4-1.4z" />,
    captions: <path d="M4 5h16a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1zm2 8v2h5v-2H6zm7 0v2h5v-2h-5zM6 9v2h5V9H6zm7 0v2h5V9h-5z" />,
    fullscreen: <path d="M4 4h6v2H6v4H4V4zm10 0h6v6h-2V6h-4V4zM4 14h2v4h4v2H4v-6zm14 0h2v6h-6v-2h4v-4z" />,
    close: <path d="m6 4 6 6 6-6 2 2-6 6 6 6-2 2-6-6-6 6-2-2 6-6-6-6 2-2z" />,
  };
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" className="icon">
      {paths[name]}
    </svg>
  );
}

function requestFullscreen(node: HTMLElement | null): void {
  if (!node) return;
  if (document.fullscreenElement) {
    void document.exitFullscreen();
    return;
  }
  const target = node as HTMLElement & { webkitRequestFullscreen?: () => void };
  if (target.requestFullscreen) {
    void target.requestFullscreen().catch(() => undefined);
    return;
  }
  if (target.webkitRequestFullscreen) {
    target.webkitRequestFullscreen();
    return;
  }
  const video = node.querySelector("video") as (HTMLVideoElement & { webkitEnterFullscreen?: () => void }) | null;
  video?.webkitEnterFullscreen?.();
}

export function PlayerControls({
  player,
  onToggle,
  onNudge,
  onScrub,
  onScrubStart,
  onScrubEnd,
  onRate,
  onLoopToggle,
  onClearLoop,
  captions,
  fullscreenRef,
  extra,
  keyboard = true,
  compact = false,
}: PlayerControlsProps) {
  const progress = player.duration ? (player.time / player.duration) * 100 : 0;
  const rateOptions = RATES.includes(player.rate) ? RATES : [...RATES, player.rate].sort((left, right) => left - right);

  useEffect(() => {
    if (!keyboard) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey) return;
      const target = event.target instanceof HTMLElement ? event.target : null;
      if (target?.closest("input, textarea, select, [contenteditable='true']")) return;
      if (event.key === " " && target?.closest("button, a")) return;
      switch (event.key) {
        case " ":
          if (event.repeat) return;
          event.preventDefault();
          onToggle();
          break;
        case "ArrowLeft":
          event.preventDefault();
          onNudge(-5);
          break;
        case "ArrowRight":
          event.preventDefault();
          onNudge(5);
          break;
        case "ArrowUp":
          event.preventDefault();
          player.setVolume((player.muted ? 0 : player.volume) + 0.1);
          break;
        case "ArrowDown":
          event.preventDefault();
          player.setVolume((player.muted ? 0 : player.volume) - 0.1);
          break;
        default:
          return;
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [keyboard, onNudge, onToggle, player]);

  return (
    <div className={compact ? "player-controls compact" : "player-controls"} role="group" aria-label="播放控制">
      <div className="pc-main">
        <div className="pc-transport">
          <button type="button" className="pc-btn" onClick={() => onNudge(-10)} aria-label="后退 10 秒" title="后退 10 秒">
            <Icon name="back10" />
            <span>10</span>
          </button>
          <button type="button" className="pc-btn" onClick={() => onNudge(-5)} aria-label="后退 5 秒" title="后退 5 秒">
            <Icon name="back5" />
            <span>5</span>
          </button>
          <button type="button" className="pc-play" onClick={onToggle} aria-label={player.playing ? "暂停" : "播放"} title="空格播放/暂停">
            <Icon name={player.playing ? "pause" : "play"} />
          </button>
          <button type="button" className="pc-btn" onClick={() => onNudge(5)} aria-label="前进 5 秒" title="前进 5 秒">
            <Icon name="forward5" />
            <span>5</span>
          </button>
          <button type="button" className="pc-btn" onClick={() => onNudge(10)} aria-label="前进 10 秒" title="前进 10 秒">
            <Icon name="forward10" />
            <span>10</span>
          </button>
        </div>

        <div className="pc-scrubber">
          <input
            type="range"
            min={0}
            max={Math.max(player.duration, 0.1)}
            step={0.01}
            value={Math.min(player.time, player.duration || 0)}
            style={{ ["--progress" as string]: `${progress}%` }}
            onPointerDown={onScrubStart}
            onChange={(event) => onScrub(Number(event.target.value))}
            onPointerUp={(event) => onScrubEnd?.(Number((event.target as HTMLInputElement).value))}
            aria-label="播放进度"
          />
          <div className="pc-clock">
            <span>{formatTime(player.time)}</span>
            <span>{formatTime(player.duration)}</span>
          </div>
        </div>

        <div className="pc-actions">
          <div className="pc-volume">
            <button
              type="button"
              className="pc-btn pc-icon"
              onClick={player.toggleMute}
              aria-label={player.muted ? "取消静音" : "静音"}
              title={player.muted ? "取消静音" : "静音"}
            >
              <Icon name={player.muted ? "muted" : "volume"} />
            </button>
            <input
              type="range"
              min={0}
              max={1}
              step={0.05}
              value={player.muted ? 0 : player.volume}
              onChange={(event) => player.setVolume(Number(event.target.value))}
              aria-label="音量"
            />
          </div>

          <label className="pc-rate">
            <span className="sr-only">播放速度</span>
            <select value={player.rate} onChange={(event) => onRate(Number(event.target.value))} aria-label="播放速度">
              {rateOptions.map((rate) => (
                <option key={rate} value={rate}>
                  {rate}×
                </option>
              ))}
            </select>
          </label>

          {captions ? (
            <button
              type="button"
              className={captions.visible ? "pc-btn pc-icon active" : "pc-btn pc-icon"}
              onClick={captions.onToggle}
              aria-label={captions.visible ? "关闭字幕" : "打开字幕"}
              aria-pressed={captions.visible}
              title={captions.visible ? "关闭字幕" : "打开字幕"}
            >
              <Icon name="captions" />
            </button>
          ) : null}

          <label className="pc-loop" title="A-B 循环">
            <input type="checkbox" checked={player.loopEnabled} onChange={(event) => onLoopToggle(event.target.checked)} />
            <span>A-B</span>
          </label>

          <button
            type="button"
            className="pc-btn pc-icon"
            onClick={() => requestFullscreen(fullscreenRef?.current ?? null)}
            aria-label="全屏"
            title="全屏"
          >
            <Icon name="fullscreen" />
          </button>
        </div>
      </div>

      <div className="pc-meta">
        {player.loop ? (
          <span className="pc-loop-chip">
            <span className="pc-loop-dot" aria-hidden="true" />
            A-B {formatTimePrecise(player.loop.start)}–{formatTimePrecise(player.loop.end)}
            {player.loopCount > 0 ? <b>×{player.loopCount}</b> : null}
            <button type="button" onClick={onClearLoop} aria-label="取消 A-B 循环">
              <Icon name="close" />
            </button>
          </span>
        ) : (
          <span className="pc-hint">点按文本定位到时间锚点；空格播放，←/→ 5 秒，↑/↓ 音量</span>
        )}
        {extra}
      </div>
    </div>
  );
}
