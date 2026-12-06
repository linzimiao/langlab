import { useEffect, useMemo, useRef, useState } from "react";
import {
  activeWord,
  formatTime,
  formatTimePrecise,
  levelLabel,
  phenomenonLabel,
  subtitleLines,
  subtitleModeLabel,
} from "../../core/lib";
import type { AlignmentUnit, Cue, Level, SubtitleMode } from "../../core/types";
import {
  LayerControls,
  SubtitleRenderer,
  type FoldGroup,
  type LayerId,
  type LayerState,
  type RenderDocument,
  type RenderToken,
  type RenderVariant,
} from "../../packages/subtitles";
import { GuidanceAnchorButton } from "../../features/guidance/GuidanceAnchorButton";

interface Props {
  cues: Cue[];
  units: AlignmentUnit[];
  time: number;
  activeCueId: string | null;
  mode: SubtitleMode;
  level: Level;
  loopUnitId: string | null;
  document: RenderDocument | null;
  layers: LayerState;
  collapsedGroups: string[];
  onModeChange: (mode: SubtitleMode) => void;
  onSeekCue: (cue: Cue) => void;
  onSeekWord: (cue: Cue, wordId: string, start: number, end: number, surface: string) => void;
  onSeekPhenomenon: (unit: AlignmentUnit) => void;
  onTokenSeek: (token: RenderToken) => void;
  onFoldSeek: (group: FoldGroup) => void;
  onFoldToggle: (group: FoldGroup) => void;
  onLayerToggle: (id: LayerId) => void;
}

const MODES: SubtitleMode[] = ["standard", "spoken", "dual", "off"];

function variantFor(mode: SubtitleMode): RenderVariant {
  if (mode === "spoken") return "spoken";
  if (mode === "dual") return "dual";
  return "standard";
}

export function SubtitlePanel({
  cues,
  units,
  time,
  activeCueId,
  mode,
  level,
  loopUnitId,
  document,
  layers,
  collapsedGroups,
  onModeChange,
  onSeekCue,
  onSeekWord,
  onSeekPhenomenon,
  onTokenSeek,
  onFoldSeek,
  onFoldToggle,
  onLayerToggle,
}: Props) {
  const listRef = useRef<HTMLDivElement | null>(null);
  const [follow, setFollow] = useState(true);
  const activeCue = useMemo(
    () => cues.find((cue) => cue.id === activeCueId) ?? null,
    [cues, activeCueId],
  );
  const lines = subtitleLines(activeCue, mode);
  const word = activeWord(activeCue, time);
  const chunks = useMemo(
    () => (activeCue ? units.filter((unit) => unit.level === "chunk" && unit.parent_id === activeCue.id) : []),
    [units, activeCue],
  );

  useEffect(() => {
    if (!follow || !activeCueId || !listRef.current) return;
    const node = listRef.current.querySelector<HTMLElement>(`[data-cue="${activeCueId}"]`);
    node?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [activeCueId, follow]);

  return (
    <section className="subtitle-panel" aria-label="字幕与文本标签">
      <header className="panel-head">
        <div>
          <p className="eyebrow">SUBTITLES · RENDERDOCUMENT v1.0.0</p>
          <h3>标准形式 × 口语缩减 × 七层标注</h3>
        </div>
        <div className="subtitle-modes" role="group" aria-label="字幕模式">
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
      </header>

      {mode !== "off" && activeCue && lines ? (
        <div className="current-cue">
          <div className="cue-meta">
            <span className="speaker-dot" style={{ background: activeCue.speaker_color ?? undefined }} />
            <span className="speaker-name">{activeCue.speaker}</span>
            <span className="cue-time">
              {formatTime(activeCue.start)} – {formatTime(activeCue.end)}
            </span>
            <span className="cue-index">
              第 {cues.findIndex((cue) => cue.id === activeCue.id) + 1} / {cues.length} 句
            </span>
            <button
              type="button"
              className={loopUnitId === activeCue.id ? "mini-btn active" : "mini-btn"}
              onClick={() => onSeekCue(activeCue)}
            >
              循环本句
            </button>
            <GuidanceAnchorButton
              anchor={{
                type: "sentence",
                id: activeCue.utterance_id,
                sentence_id: activeCue.utterance_id,
                text: activeCue.text,
                ordinal: cues.findIndex((cue) => cue.id === activeCue.id) + 1,
                start_ms: Math.round(activeCue.start * 1000),
                end_ms: Math.round(activeCue.end * 1000),
                annotation_id: activeCue.id,
              }}
            />
          </div>

          {document ? (
            <div className="cue-rendered">
              <div className="cue-render-head">
                <span className="chip chip-quiet">data-only · 无 HTML</span>
                <LayerControls layers={layers} onToggle={onLayerToggle} className="compact" />
              </div>
              <SubtitleRenderer
                document={document}
                variant={variantFor(mode)}
                layers={layers}
                collapsedGroups={collapsedGroups}
                activeTokenId={word?.id ?? null}
                sentenceId={activeCue.id}
                showSpeakers={false}
                onTokenClick={onTokenSeek}
                onFoldToggle={onFoldToggle}
                onFoldSeek={onFoldSeek}
                className="cue-renderer"
              />
              <p className="render-hint">
                点击任意 token 精准定位并按词循环；点击「＋填充词 / ＋自我修正」展开折叠组。
              </p>
            </div>
          ) : (
            <>
              <p className="cue-standard" lang="en">
                {lines.primary}
              </p>
              {lines.secondary ? (
                <p className="cue-spoken" lang="en">
                  <span className="cue-spoken-tag">口语</span>
                  {lines.secondary}
                </p>
              ) : null}

              <div className="word-track" aria-label="词级时间锚点">
                {activeCue.words.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    className={word?.id === item.id ? "word-chip active" : "word-chip"}
                    title={`${formatTimePrecise(item.start)} – ${formatTimePrecise(item.end)}${item.is_uncertain ? "（识别不确定）" : ""}`}
                    onClick={() => onSeekWord(activeCue, item.id, item.start, item.end, item.surface)}
                  >
                    {item.surface}
                    {item.is_uncertain ? <i className="uncertain">?</i> : null}
                  </button>
                ))}
              </div>
              <p className="render-hint">字幕文档尚未生成，已回退到 v0.2 词级标签。</p>
            </>
          )}

          {level === "chunk" && chunks.length > 0 ? (
            <div className="chunk-track" aria-label="语块标签">
              {chunks.map((chunk) => (
                <button
                  key={chunk.id}
                  type="button"
                  className={loopUnitId === chunk.id ? "chunk-chip active" : "chunk-chip"}
                  onClick={() => onSeekPhenomenon(chunk)}
                >
                  <span>{formatTime(chunk.start)}</span>
                  {chunk.text}
                </button>
              ))}
            </div>
          ) : null}

          {activeCue.phenomena.length > 0 ? (
            <div className="phenomena-row" aria-label="发音现象标签">
              {activeCue.phenomena.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className={loopUnitId === item.id ? "phenomenon-chip active" : "phenomenon-chip"}
                  title={item.note ?? undefined}
                  onClick={() => onSeekPhenomenon(item)}
                >
                  <span className="phenomenon-kind">{phenomenonLabel(item.phenomenon_kind)}</span>
                  <span className="phenomenon-text">{item.spoken_text ?? item.text}</span>
                </button>
              ))}
            </div>
          ) : null}
        </div>
      ) : (
        <div className="current-cue muted">
          <p>字幕已关闭。专注听音，随时可以切换回「标准 / 口语 / 双语」。</p>
        </div>
      )}

      {mode !== "off" ? (
        <>
          <div className="transcript-head">
            <span>完整逐字稿 · {cues.length} 句</span>
            <label className="follow-toggle">
              <input type="checkbox" checked={follow} onChange={(event) => setFollow(event.target.checked)} />
              跟随播放
            </label>
          </div>

          <div className="transcript" ref={listRef}>
            {cues.map((cue) => {
              const cueLines = subtitleLines(cue, mode === "spoken" ? "spoken" : "standard");
              if (!cueLines) return null;
              return (
                <button
                  key={cue.id}
                  type="button"
                  data-cue={cue.id}
                  className={cue.id === activeCueId ? "cue-row active" : "cue-row"}
                  onClick={() => onSeekCue(cue)}
                >
                  <span className="cue-row-time">{formatTime(cue.start)}</span>
                  <span className="cue-row-body">
                    <span className="cue-row-meta">
                      {cue.speaker}
                      {cue.phenomena.length > 0 ? (
                        <em>{cue.phenomena.map((item) => phenomenonLabel(item.phenomenon_kind)).join(" · ")}</em>
                      ) : null}
                    </span>
                    <span className="cue-row-text" lang="en">
                      {cueLines.primary}
                    </span>
                    {cue.spoken_text !== cue.text && mode === "dual" ? (
                      <span className="cue-row-spoken" lang="en">
                        {cue.spoken_text}
                      </span>
                    ) : null}
                  </span>
                </button>
              );
            })}
          </div>
        </>
      ) : null}

      <p className="panel-footnote">
        当前层级：<b>{levelLabel(level)}</b>。字幕由 <code>RenderDocument v1.0.0</code> 数据驱动；
        点击任意句子、词或发音现象，会在媒体中精准定位并进入循环；关闭「循环」即可继续顺播。
      </p>
    </section>
  );
}
