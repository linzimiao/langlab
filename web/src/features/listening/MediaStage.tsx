import { useState } from "react";
import { formatRate, formatTime, formatTimePrecise, levelLabel } from "../../core/lib";
import type { PlayerData } from "../../core/types";
import type { useMediaPlayer } from "../../core/useMediaPlayer";
import type { SubtitleLines } from "../../core/lib";
import type { Cue } from "../../core/types";

interface Props {
  data: PlayerData;
  player: ReturnType<typeof useMediaPlayer>;
  activeCue: Cue | null;
  subtitle: SubtitleLines | null;
  subtitleLabel: string;
  onToggle: () => void;
  onScrubStart: () => void;
  onScrub: (seconds: number) => void;
  onScrubEnd: (seconds: number) => void;
  onRate: (rate: number) => void;
  onSource: (source: "video" | "audio") => void;
  onLoopToggle: (enabled: boolean) => void;
  onClearLoop: () => void;
}

function Icon({ name }: { name: "play" | "pause" | "back" | "forward" | "loop" | "video" | "audio" | "close" }) {
  const paths: Record<string, JSX.Element> = {
    play: <path d="M8 5v14l11-7z" />,
    pause: <path d="M6 5h4v14H6zm8 0h4v14h-4z" />,
    back: <path d="M12 5V2L7 6l5 4V7a5 5 0 1 1-5 5H5a7 7 0 1 0 7-7z" />,
    forward: <path d="M12 5V2l5 4-5 4V7a5 5 0 1 0 5 5h2a7 7 0 1 1-7-7z" />,
    loop: <path d="M17 2l4 4-4 4V7H7a3 3 0 0 0-3 3v2H2v-2a5 5 0 0 1 5-5h10V2zM7 22l-4-4 4-4v3h10a3 3 0 0 0 3-3v-2h2v2a5 5 0 0 1-5 5H7v3z" />,
    video: <path d="M3 6a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6zm14 2.5 4-2.5v12l-4-2.5v-7z" />,
    audio: <path d="M4 9h3l4-4v14l-4-4H4V9zm12.5-1.5a6 6 0 0 1 0 9l-1.4-1.4a4 4 0 0 0 0-6.2l1.4-1.4zm2.8-2.8a10 10 0 0 1 0 14.6l-1.4-1.4a8 8 0 0 0 0-11.8l1.4-1.4z" />,
    close: <path d="m6 4 6 6 6-6 2 2-6 6 6 6-2 2-6-6-6 6-2-2 6-6-6-6 2-2z" />,
  };
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true" className="icon">
      {paths[name]}
    </svg>
  );
}

export function MediaStage({
  data,
  player,
  activeCue,
  subtitle,
  subtitleLabel,
  onToggle,
  onScrubStart,
  onScrub,
  onScrubEnd,
  onRate,
  onSource,
  onLoopToggle,
  onClearLoop,
}: Props) {
  const [mediaError, setMediaError] = useState<string | null>(null);
  const progress = player.duration ? (player.time / player.duration) * 100 : 0;

  const handleError = () => {
    setMediaError("媒体文件未找到。请先运行 make demo-media 并确认 API 已启动。");
    if (player.source === "video" && data.media.audio_url) onSource("audio");
  };

  return (
    <section className="media-stage" aria-label="听力播放器">
      <div className="stage-topline">
        <div className="source-switch" role="group" aria-label="媒体来源">
          <button
            type="button"
            className={player.source === "video" ? "source-btn active" : "source-btn"}
            disabled={!data.media.video_url}
            onClick={() => onSource("video")}
          >
            <Icon name="video" /> 视频
          </button>
          <button
            type="button"
            className={player.source === "audio" ? "source-btn active" : "source-btn"}
            disabled={!data.media.audio_url}
            onClick={() => onSource("audio")}
          >
            <Icon name="audio" /> 音频
          </button>
        </div>
        <div className="stage-chips">
          {player.loop ? (
            <span className="chip chip-loop">
              <Icon name="loop" />
              循环 {levelLabel(player.loop.level)} · {formatTimePrecise(player.loop.start)}–
              {formatTimePrecise(player.loop.end)}
              {player.loopCount > 0 ? <b> ×{player.loopCount}</b> : null}
              <button type="button" className="chip-x" onClick={onClearLoop} aria-label="取消循环">
                <Icon name="close" />
              </button>
            </span>
          ) : (
            <span className="chip chip-quiet">点击字幕或标签即可定位循环</span>
          )}
          <span className="chip">{formatRate(player.rate)}</span>
        </div>
      </div>

      <div className={`stage-frame ${player.source === "audio" ? "audio-mode" : ""}`}>
        {player.source === "video" && data.media.video_url ? (
          <video
            ref={player.videoRef}
            className="stage-media"
            src={data.media.video_url}
            poster={data.media.poster_url ?? undefined}
            playsInline
            preload="metadata"
            onError={handleError}
            onClick={onToggle}
          />
        ) : (
          <>
            <audio ref={player.audioRef} src={data.media.audio_url ?? undefined} preload="metadata" onError={handleError} />
            <div
              className="audio-cover"
              style={{ backgroundImage: data.media.poster_url ? `url(${data.media.poster_url})` : undefined }}
            >
              <div className="audio-wave" aria-hidden="true">
                {Array.from({ length: 28 }).map((_, index) => (
                  <span key={index} className={player.playing ? "bar playing" : "bar"} style={{ animationDelay: `${index * 45}ms` }} />
                ))}
              </div>
              <p className="audio-caption">AUDIO ONLY · 音频模式</p>
            </div>
          </>
        )}

        {!player.playing ? (
          <button type="button" className="stage-play" onClick={onToggle} aria-label="播放">
            <Icon name="play" />
          </button>
        ) : null}

        {subtitle ? (
          <div className="stage-subtitle">
            <span className="stage-subtitle-label">{subtitleLabel}</span>
            <p className="stage-subtitle-primary">{subtitle.primary}</p>
            {subtitle.secondary ? <p className="stage-subtitle-secondary">{subtitle.secondary}</p> : null}
            {activeCue ? (
              <span className="stage-cue-meta">
                {activeCue.speaker} · {formatTime(activeCue.start)}
              </span>
            ) : null}
          </div>
        ) : null}

        <div className="stage-badges">
          <span className={data.media.demo_video ? "badge badge-warn" : "badge"}>
            {data.media.demo_video ? "临时视频预览" : "许可媒体"}
          </span>
          <span className="badge badge-quiet">{data.media.license_status}</span>
        </div>
      </div>

      {mediaError ? <p className="media-error">{mediaError}</p> : null}

      <div className="transport">
        <div className="transport-main">
          <button type="button" className="round-btn" onClick={() => onScrub(Math.max(0, player.time - 5))} aria-label="后退 5 秒">
            <Icon name="back" />
            <span>5</span>
          </button>
          <button type="button" className="play-btn" onClick={onToggle} aria-label={player.playing ? "暂停" : "播放"}>
            <Icon name={player.playing ? "pause" : "play"} />
          </button>
          <button
            type="button"
            className="round-btn"
            onClick={() => onScrub(Math.min(player.duration, player.time + 5))}
            aria-label="前进 5 秒"
          >
            <Icon name="forward" />
            <span>5</span>
          </button>

          <div className="scrubber">
            <input
              type="range"
              min={0}
              max={Math.max(player.duration, 0.1)}
              step={0.01}
              value={Math.min(player.time, player.duration || 0)}
              style={{ ["--progress" as string]: `${progress}%` }}
              onPointerDown={onScrubStart}
              onChange={(event) => onScrub(Number(event.target.value))}
              onPointerUp={(event) => onScrubEnd(Number((event.target as HTMLInputElement).value))}
              aria-label="播放进度"
            />
            <div className="scrubber-meta">
              <span>{formatTime(player.time)}</span>
              <span>{formatTime(player.duration)}</span>
            </div>
          </div>

          <label className="loop-toggle">
            <input
              type="checkbox"
              checked={player.loopEnabled}
              onChange={(event) => onLoopToggle(event.target.checked)}
            />
            <span>循环</span>
          </label>
        </div>

        <div className="rate-row" role="group" aria-label="播放速度">
          <span className="rate-label">速度</span>
          {data.playback.speeds.map((speed) => (
            <button
              key={speed}
              type="button"
              className={Math.abs(speed - player.rate) < 0.001 ? "rate-chip active" : "rate-chip"}
              onClick={() => onRate(speed)}
            >
              {formatRate(speed)}
            </button>
          ))}
        </div>
      </div>
    </section>
  );
}
