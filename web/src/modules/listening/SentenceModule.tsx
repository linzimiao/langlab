import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { formatTime, subtitleLines, subtitleModeLabel } from "../../core/lib";
import { useFollowScroll } from "../../core/useFollowScroll";
import type { Cue, SubtitleMode } from "../../core/types";

interface Props {
  cues: Cue[];
  mode: SubtitleMode;
  activeCueId: string | null;
  follow: boolean;
  onModeChange: (mode: SubtitleMode) => void;
  onFollowChange: (follow: boolean) => void;
  onManualInteract: () => void;
  onSeekCue: (cue: Cue) => void;
  onOpenDetails: (cue: Cue) => void;
}

type TranscriptView = "sentence" | "full";
const MODES: SubtitleMode[] = ["standard", "spoken", "dual", "off"];

export function SentenceModule({
  cues,
  mode,
  activeCueId,
  follow,
  onModeChange,
  onFollowChange,
  onManualInteract,
  onSeekCue,
  onOpenDetails,
}: Props) {
  const listRef = useRef<HTMLDivElement | null>(null);
  const [view, setView] = useState<TranscriptView>("sentence");
  useFollowScroll(listRef, activeCueId, follow, onManualInteract);

  const activeIndex = useMemo(
    () => cues.findIndex((cue) => cue.id === activeCueId),
    [cues, activeCueId],
  );

  const scrollToActive = useCallback(() => {
    if (!follow || !activeCueId || !listRef.current) return;
    const container = listRef.current;
    const node = container.querySelector<HTMLElement>(
      `[data-follow-id="${activeCueId.replace(/"/g, '\\"')}"]`,
    );
    if (!node) return;
    const containerRect = container.getBoundingClientRect();
    const nodeRect = node.getBoundingClientRect();
    container.scrollTo({
      top: Math.max(
        0,
        container.scrollTop +
          nodeRect.top -
          containerRect.top -
          (container.clientHeight - nodeRect.height) / 2,
      ),
      behavior: "smooth",
    });
  }, [activeCueId, follow]);

  useEffect(() => {
    scrollToActive();
    // Re-anchor when switching between sentence rows and full text.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view]);

  return (
    <section className="panel sentence-module" aria-label="句子逐字稿">
      <header className="sentence-head">
        <div>
          <p className="eyebrow">TRANSCRIPT · 逐句</p>
          <h3>
            句子 <span className="sentence-count">{cues.length}</span>
          </h3>
        </div>
        <div className="sentence-head-actions">
          <label className="follow-toggle">
            <input
              type="checkbox"
              data-testid="follow-toggle"
              checked={follow}
              onChange={(event) => onFollowChange(event.target.checked)}
            />
            跟随播放
          </label>
          <button
            type="button"
            className={view === "full" ? "mode-btn active" : "mode-btn"}
            data-testid="transcript-full-toggle"
            aria-pressed={view === "full"}
            onClick={() => setView((current) => (current === "full" ? "sentence" : "full"))}
          >
            {view === "full" ? "按句" : "全文"}
          </button>
        </div>
      </header>

      <div className="subtitle-modes sentence-modes" role="group" aria-label="字幕模式">
        {MODES.map((item) => (
          <button
            key={item}
            type="button"
            className={mode === item ? "mode-btn active" : "mode-btn"}
            onClick={() => onModeChange(item)}
          >
            {subtitleModeLabel(item)}
          </button>
        ))}
      </div>

      {cues.length === 0 ? <p className="empty-note">当前素材还没有逐字稿。</p> : null}

      {view === "sentence" ? (
        <div className="sentence-list" ref={listRef} data-testid="sentence-list">
          {cues.map((cue, index) => {
            const lines = subtitleLines(cue, mode === "spoken" ? "spoken" : "standard");
            if (!lines) return null;
            const active = cue.id === activeCueId;
            return (
              <div
                key={cue.id}
                data-follow-id={cue.id}
                data-cue={cue.id}
                className={active ? "sentence-row active" : "sentence-row"}
              >
                <button
                  type="button"
                  className="sentence-seek"
                  onClick={() => onSeekCue(cue)}
                  aria-label={`跳到第 ${index + 1} 句并播放`}
                >
                  <span className="sentence-index">{String(index + 1).padStart(2, "0")}</span>
                  <span className="sentence-time">{formatTime(cue.start)}</span>
                  <span className="sentence-text" lang="en">
                    {lines.primary}
                  </span>
                  {mode === "dual" && cue.spoken_text !== cue.text ? (
                    <span className="sentence-spoken" lang="en">
                      {cue.spoken_text}
                    </span>
                  ) : null}
                </button>
                <button
                  type="button"
                  className="sentence-detail"
                  onClick={() => onOpenDetails(cue)}
                  title="打开本句的七层标注"
                  aria-label={`查看第 ${index + 1} 句详情`}
                >
                  ⋯
                </button>
              </div>
            );
          })}
        </div>
      ) : (
        <div className="sentence-full" ref={listRef} data-testid="sentence-full">
          {cues.map((cue) => {
            const lines = subtitleLines(cue, mode === "spoken" ? "spoken" : "standard");
            if (!lines) return null;
            return (
              <button
                key={cue.id}
                type="button"
                data-follow-id={cue.id}
                data-cue={cue.id}
                className={cue.id === activeCueId ? "sentence-full-seg active" : "sentence-full-seg"}
                onClick={() => onSeekCue(cue)}
                lang="en"
              >
                {lines.primary}{" "}
              </button>
            );
          })}
        </div>
      )}

      <footer className="sentence-foot">
        <span>
          {activeIndex >= 0 ? `第 ${activeIndex + 1} / ${cues.length} 句` : "等待播放"}
        </span>
        <span>点击句子定位并播放；⋯ 打开详情抽屉。</span>
      </footer>
    </section>
  );
}
