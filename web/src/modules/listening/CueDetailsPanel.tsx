import { useCallback, useMemo, useRef } from "react";
import {
  activeWord,
  formatTime,
  formatTimePrecise,
  subtitleLines,
  subtitleModeLabel,
} from "../../core/lib";
import { useFollowScroll } from "../../core/useFollowScroll";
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
import { PronunciationInline, phenomenaForChunk, sentencePhenomena } from "./PronunciationInline";

interface Props {
  cue: Cue | null;
  cues: Cue[];
  units: AlignmentUnit[];
  time: number;
  mode: SubtitleMode;
  level: Level;
  loopUnitId: string | null;
  document: RenderDocument | null;
  layers: LayerState;
  collapsedGroups: string[];
  follow: boolean;
  selectedUnitId: string | null;
  onManualInteract: () => void;
  onSeekCue: (cue: Cue) => void;
  onSeekWord: (cue: Cue, wordId: string, start: number, end: number, surface: string) => void;
  onSeekPhenomenon: (unit: AlignmentUnit) => void;
  onTokenSeek: (token: RenderToken) => void;
  onFoldSeek: (group: FoldGroup) => void;
  onFoldToggle: (group: FoldGroup) => void;
  onLayerToggle: (id: LayerId) => void;
}

function variantFor(mode: SubtitleMode): RenderVariant {
  if (mode === "spoken") return "spoken";
  if (mode === "dual") return "dual";
  return "standard";
}

export function CueDetailsPanel({
  cue,
  cues,
  units,
  time,
  mode,
  level,
  loopUnitId,
  document,
  layers,
  collapsedGroups,
  follow,
  selectedUnitId,
  onManualInteract,
  onSeekCue,
  onSeekWord,
  onSeekPhenomenon,
  onTokenSeek,
  onFoldSeek,
  onFoldToggle,
  onLayerToggle,
}: Props) {
  const rendererRef = useRef<HTMLDivElement | null>(null);
  const chunkRef = useRef<HTMLDivElement | null>(null);
  const word = activeWord(cue, time);
  const lines = subtitleLines(cue, mode === "off" ? "standard" : mode);
  const chunks = useMemo(
    () => (cue ? units.filter((unit) => unit.level === "chunk" && unit.parent_id === cue.id) : []),
    [units, cue],
  );
  const phenomena = useMemo(
    () => (cue ? sentencePhenomena(units, cue.id) : []),
    [units, cue],
  );
  const activeChunk = useMemo(() => {
    if (!cue) return null;
    const ms = time * 1000;
    return (
      chunks.find((chunk) => chunk.start * 1000 <= ms && ms < chunk.end * 1000) ?? null
    );
  }, [chunks, cue, time]);

  const tokenFocus = selectedUnitId && selectedUnitId !== cue?.id ? selectedUnitId : word?.id ?? null;
  const followToken = useCallback(() => onManualInteract(), [onManualInteract]);
  useFollowScroll(rendererRef, tokenFocus, follow, followToken);
  useFollowScroll(chunkRef, activeChunk?.id ?? null, follow, followToken);

  if (!cue) {
    return <p className="empty-note">播放后选择一个句子，这里会显示它的七层标注。</p>;
  }

  const ordinal = cues.findIndex((item) => item.id === cue.id) + 1;

  return (
    <div className="cue-details" data-testid="cue-details">
      <div className="cue-meta">
        <span className="speaker-dot" style={{ background: cue.speaker_color ?? undefined }} />
        <span className="speaker-name">{cue.speaker}</span>
        <span className="cue-time">
          {formatTime(cue.start)} – {formatTime(cue.end)}
        </span>
        <span className="cue-index">
          第 {ordinal} / {cues.length} 句
        </span>
        <button
          type="button"
          className={loopUnitId === cue.id ? "mini-btn active" : "mini-btn"}
          onClick={() => onSeekCue(cue)}
        >
          循环本句
        </button>
        <GuidanceAnchorButton
          anchor={{
            type: "sentence",
            id: cue.utterance_id,
            sentence_id: cue.utterance_id,
            text: cue.text,
            ordinal,
            start_ms: Math.round(cue.start * 1000),
            end_ms: Math.round(cue.end * 1000),
            annotation_id: cue.id,
          }}
        />
      </div>

      {document ? (
        <div className="cue-rendered" ref={rendererRef}>
          <div className="cue-render-head">
            <span className="chip chip-quiet">data-only · 无 HTML</span>
            <LayerControls layers={layers} onToggle={onLayerToggle} className="compact" />
          </div>
          <SubtitleRenderer
            document={document}
            variant={variantFor(mode === "off" ? "dual" : mode)}
            layers={layers}
            collapsedGroups={collapsedGroups}
            activeTokenId={word?.id ?? null}
            sentenceId={cue.id}
            showSpeakers={false}
            onTokenClick={onTokenSeek}
            onFoldToggle={onFoldToggle}
            onFoldSeek={onFoldSeek}
            className="cue-renderer"
          />
          <p className="render-hint">
            点击任意 token 精准定位并按词循环；点击「＋填充词 / ＋自我修正」展开折叠组。当前高亮会随播放自动滚动。
          </p>
        </div>
      ) : (
        <>
          <p className="cue-standard" lang="en">
            {lines?.primary}
          </p>
          {lines?.secondary ? (
            <p className="cue-spoken" lang="en">
              <span className="cue-spoken-tag">口语</span>
              {lines.secondary}
            </p>
          ) : null}
          <div className="word-track" aria-label="词级时间锚点">
            {cue.words.map((item) => (
              <button
                key={item.id}
                type="button"
                data-follow-id={item.id}
                className={word?.id === item.id ? "word-chip active" : "word-chip"}
                title={`${formatTimePrecise(item.start)} – ${formatTimePrecise(item.end)}${item.is_uncertain ? "（识别不确定）" : ""}`}
                onClick={() => onSeekWord(cue, item.id, item.start, item.end, item.surface)}
              >
                {item.surface}
                {item.is_uncertain ? <i className="uncertain">?</i> : null}
              </button>
            ))}
          </div>
        </>
      )}

      {level === "chunk" && chunks.length > 0 ? (
        <div className="chunk-track" aria-label="语块标签" ref={chunkRef}>
          {chunks.map((chunk) => {
            const matched = phenomenaForChunk(phenomena, chunk);
            return (
              <div key={chunk.id} className="chunk-entry" data-testid="detail-chunk-row">
                <button
                  type="button"
                  data-follow-id={chunk.id}
                  className={activeChunk?.id === chunk.id ? "chunk-chip active" : "chunk-chip"}
                  onClick={() => onSeekPhenomenon(chunk)}
                >
                  <span>{formatTime(chunk.start)}</span>
                  {chunk.text}
                </button>
                {matched.length > 0 ? (
                  <PronunciationInline
                    phenomena={matched}
                    onSeek={onSeekPhenomenon}
                    className="compact"
                    testId="detail-chunk-pron"
                  />
                ) : null}
              </div>
            );
          })}
        </div>
      ) : null}

      {phenomena.length > 0 ? (
        <div className="phenomena-row" aria-label="发音现象标签">
          <PronunciationInline
            phenomena={phenomena}
            onSeek={onSeekPhenomenon}
            className="compact"
            testId="detail-pron-inline"
          />
        </div>
      ) : null}

      <p className="panel-footnote">
        当前层级：<b>{level === "word" ? "单词" : level === "chunk" ? "语块" : level === "sentence" ? "句子" : "发音现象"}</b>。
        字幕模式：<b>{subtitleModeLabel(mode)}</b>。所有标注都收在这个抽屉里，播放与点选不会把整页滚走。
      </p>
    </div>
  );
}
