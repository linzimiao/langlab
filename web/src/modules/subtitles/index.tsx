import { useEffect, useMemo, useRef, useState } from "react";
import { anonymousId } from "../../core/anonymous";
import { api } from "../../core/api";
import { useLanguage } from "../../core/i18n";
import { activeCueIndex } from "../../core/lib";
import { PlayerControls } from "../../core/PlayerControls";
import { activateSeek, nudgeSeek, rangeFromFold, rangeFromToken } from "../../core/seek";
import { useMediaPlayer } from "../../core/useMediaPlayer";
import type { PlayerData } from "../../core/types";
import type { ModuleComponentProps, ModuleDefinition, SlotComponentProps } from "../../core/modules/types";
import {
  LAYER_LABELS,
  LayerControls,
  SubtitleRenderer,
  defaultCollapsedGroups,
  defaultLayerState,
  formatMs,
  toggleLayer,
  useSubtitleTelemetry,
  type LayerId,
  type LayerState,
  type FoldGroup,
  type RenderDocument,
  type RenderMode,
  type RenderToken,
} from "../../packages/subtitles";

const MODE_LABELS: Record<RenderMode, string> = {
  faithful: "忠实",
  clean: "清洗",
  dual: "双语",
  rewritten: "书面改写",
};

function SubtitlesPage({ module }: ModuleComponentProps) {
  const anon = useMemo(() => anonymousId(), []);
  const { t, contentLanguage } = useLanguage();
  const telemetry = useSubtitleTelemetry(anon, null);
  const [segments, setSegments] = useState<{ id: string; title: string | null; idx: number }[]>([]);
  const [segmentId, setSegmentId] = useState<string | null>(null);
  const [mode, setMode] = useState<RenderMode>("faithful");
  const [document, setDocument] = useState<RenderDocument | null>(null);
  const [playerData, setPlayerData] = useState<PlayerData | null>(null);
  const [layers, setLayers] = useState<LayerState | null>(null);
  const [collapsed, setCollapsed] = useState<string[]>([]);
  const [selected, setSelected] = useState<RenderToken | null>(null);
  const [captionsVisible, setCaptionsVisible] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const pendingSeek = useRef<number | null>(null);
  const playerShellRef = useRef<HTMLDivElement | null>(null);

  const player = useMediaPlayer({
    videoUrl: playerData?.media.video_url ?? null,
    audioUrl: playerData?.media.audio_url ?? null,
    fallbackDuration: playerData?.media.duration_seconds ?? 0,
  });

  useEffect(() => {
    let cancelled = false;
    setSegments([]);
    setSegmentId(null);
    setDocument(null);
    setError(null);
    setLoading(true);
    api
      .segments(contentLanguage)
      .then((items) => {
        if (cancelled) return;
        setSegments(items);
        setSegmentId(items[0]?.id ?? null);
        if (items.length === 0) {
          setError(t("language.content_empty"));
          setLoading(false);
        }
      })
      .catch((cause: unknown) => {
        if (!cancelled) {
          setError(cause instanceof Error ? cause.message : "加载素材失败");
          setLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [contentLanguage, t]);

  useEffect(() => {
    if (!segmentId) return;
    let cancelled = false;
    setLoading(true);
    api
      .subtitleRender(segmentId, mode)
      .then((doc) => {
        if (cancelled) return;
        setDocument(doc);
        setLayers(defaultLayerState(doc));
        setCollapsed(defaultCollapsedGroups(doc));
        setSelected(null);
        setError(null);
        setLoading(false);
      })
      .catch((cause: unknown) => {
        if (cancelled) return;
        setError(cause instanceof Error ? cause.message : "字幕文档加载失败");
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [segmentId, mode]);

  useEffect(() => {
    if (!segmentId) {
      setPlayerData(null);
      return;
    }
    let cancelled = false;
    setPlayerData(null);
    pendingSeek.current = null;
    api
      .player(segmentId)
      .then((payload) => {
        if (!cancelled) setPlayerData(payload);
      })
      .catch(() => {
        if (!cancelled) setPlayerData(null);
      });
    return () => {
      cancelled = true;
    };
  }, [segmentId]);

  useEffect(() => {
    if (pendingSeek.current === null || player.duration <= 0) return;
    const start = pendingSeek.current;
    pendingSeek.current = null;
    player.seek(start, { play: true });
  }, [player.duration, player.seek]);

  const research = (tokenId?: string) => ({
    content_item_id: document?.source_id,
    annotation_id: tokenId,
    variant: mode,
  });

  const changeMode = (next: RenderMode) => {
    setMode(next);
    telemetry.track(
      "subtitle_mode",
      { mode: next, module: "subtitles-workbench" },
      { content_item_id: document?.source_id, variant: next },
    );
  };

  const changeLayer = (id: LayerId) => {
    if (!layers) return;
    const next = toggleLayer(layers, id);
    setLayers(next);
    telemetry.track(
      "subtitle_layer",
      { layer_id: id, enabled: next[id], document_id: document?.document_id },
      research(),
    );
  };

  const toggleFold = (groupId: string, kind: string) => {
    const isCollapsed = collapsed.includes(groupId);
    const next = isCollapsed ? collapsed.filter((id) => id !== groupId) : [...collapsed, groupId];
    setCollapsed(next);
    telemetry.track(
      "subtitle_fold",
      {
        group_id: groupId,
        kind,
        collapsed: !isCollapsed,
        document_id: document?.document_id,
      },
      research(groupId),
    );
  };

  const seekRange = (range: ReturnType<typeof rangeFromToken>) => {
    if (player.duration > 0) {
      activateSeek(player, range, { play: true });
      return;
    }
    if (player.loopEnabled) player.armLoop(range);
    else player.clearLoop();
    pendingSeek.current = range.start;
  };

  const clickToken = (token: RenderToken) => {
    setSelected(token);
    seekRange(rangeFromToken(token));
    telemetry.track(
      "subtitle_anchor_click",
      {
        document_id: document?.document_id,
        token_id: token.id,
        alignment_unit_id: token.anchor.alignment_unit_id,
        start_ms: token.start_ms,
        end_ms: token.end_ms,
        source_module: document?.source_module,
      },
      research(token.id),
    );
  };

  const seekFold = (group: FoldGroup) => {
    const range = rangeFromFold(group, document?.tokens ?? []);
    if (range) seekRange(range);
  };

  const activeCue = playerData && playerData.cues.length > 0
    ? playerData.cues[activeCueIndex(playerData.cues, player.time)] ?? null
    : null;
  const playheadToken = document?.tokens.find((token) => {
    const ms = player.time * 1000;
    return token.start_ms <= ms && ms < token.end_ms;
  }) ?? null;
  const activeTokenId = selected?.id ?? playheadToken?.id ?? null;

  return (
    <div className="domain-page subtitles-workbench">
      <header className="page-hero">
        <div className="hero-copy">
          <p className="eyebrow">SUBTITLES · INDEPENDENT PACKAGE {module.version}</p>
          <h1>字幕工作台：数据驱动，不是 HTML 注入</h1>
          <p className="hero-summary">
            同一套 <code>RenderDocument v1.0.0</code> 契约驱动听力播放器与阅读三层占位。这里独立加载前端包，
            验证七个视觉层、折叠组与 token 锚点，不依赖听力页面的组件树。
          </p>
          <div className="hero-meta">
            <span className="chip">contract 1.0.0</span>
            <span className="chip chip-quiet">{document?.tokens.length ?? 0} tokens</span>
            <span className="chip chip-quiet">{document?.fold_groups.length ?? 0} 折叠组</span>
            <span className="chip chip-quiet">数据只读 · 无 HTML</span>
          </div>
        </div>
      </header>

      <div className="workbench-grid">
        <section className="panel workbench-main">
          <header className="panel-head">
            <div>
              <p className="eyebrow">RENDER DOCUMENT</p>
              <h3>{document?.document_id ?? "等待文档"}</h3>
            </div>
            <div className="workbench-controls">
              {segments.length > 1 ? (
                <select className="segment-select" value={segmentId ?? ""} onChange={(event) => setSegmentId(event.target.value)}>
                  {segments.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.title ?? `Segment ${item.idx}`}
                    </option>
                  ))}
                </select>
              ) : null}
              <div className="subtitle-modes" role="group" aria-label="渲染模式">
                {(Object.keys(MODE_LABELS) as RenderMode[]).map((item) => (
                  <button
                    key={item}
                    type="button"
                    className={mode === item ? "mode-btn active" : "mode-btn"}
                    onClick={() => changeMode(item)}
                  >
                    {MODE_LABELS[item]}
                  </button>
                ))}
              </div>
            </div>
          </header>

          {playerData ? (
            <div className="workbench-player" ref={playerShellRef}>
              <div className="workbench-media-frame">
                {playerData.media.video_url ? (
                  <video
                    ref={player.videoRef}
                    src={playerData.media.video_url}
                    poster={playerData.media.poster_url ?? undefined}
                    playsInline
                    preload="metadata"
                    onClick={player.toggle}
                  />
                ) : (
                  <>
                    <audio ref={player.audioRef} src={playerData.media.audio_url ?? undefined} preload="metadata" />
                    <div className="workbench-audio-cover">
                      <span>AUDIO</span>
                      <b>{playerData.segment.title ?? "音频模式"}</b>
                    </div>
                  </>
                )}
                {captionsVisible && activeCue ? (
                  <div className="stage-subtitle">
                    <p className="stage-subtitle-primary">
                      {activeCue.words.map((word) => {
                        const token = document?.tokens.find(
                          (item) =>
                            item.sentence_id === activeCue.id && Math.abs(item.start_ms / 1000 - word.start) < 0.08,
                        );
                        return token ? (
                          <button
                            key={word.id}
                            type="button"
                            className="stage-subtitle-token"
                            onClick={() => clickToken(token)}
                            title={`${word.surface} · 点击定位并循环`}
                          >
                            {word.surface}
                          </button>
                        ) : (
                          <span key={word.id}>{word.surface} </span>
                        );
                      })}
                    </p>
                  </div>
                ) : null}
              </div>
              <PlayerControls
                player={player}
                compact
                onToggle={player.toggle}
                onNudge={(delta) => nudgeSeek(player, delta)}
                onScrub={(seconds) => player.seek(seconds, { play: false, loop: null })}
                onRate={player.setRate}
                onLoopToggle={player.setLoopEnabled}
                onClearLoop={player.clearLoop}
                captions={{ visible: captionsVisible, onToggle: () => setCaptionsVisible((visible) => !visible) }}
                fullscreenRef={playerShellRef}
              />
            </div>
          ) : null}

          {layers ? <LayerControls layers={layers} onToggle={changeLayer} /> : null}
          {telemetry.error ? <p className="empty-note">字幕事件暂不可用：{telemetry.error}</p> : null}
          {error ? <p className="empty-note">{error}</p> : null}

          {loading ? (
            <div className="page-state compact">
              <div className="spinner" />
              <p>正在从 listening.transcript.source 端口生成字幕…</p>
            </div>
          ) : document ? (
            <SubtitleRenderer
              document={document}
              mode={mode}
              layers={layers ?? undefined}
              collapsedGroups={collapsed}
              activeTokenId={activeTokenId}
              showStats
              onTokenClick={clickToken}
              onFoldToggle={(group) => toggleFold(group.id, group.kind)}
              onFoldSeek={seekFold}
            />
          ) : (
            <p className="empty-note">暂无字幕文档。</p>
          )}
        </section>

        <aside className="panel workbench-side">
          <p className="eyebrow">TOKEN ANCHOR</p>
          <h3>{selected ? selected.text : "点击任意 token"}</h3>
          {selected ? (
            <dl className="anchor-list">
              <div>
                <dt>时间</dt>
                <dd>
                  {formatMs(selected.start_ms)} – {formatMs(selected.end_ms)}
                </dd>
              </div>
              <div>
                <dt>对齐单元</dt>
                <dd>
                  <code>{selected.anchor.alignment_unit_id.slice(0, 8)}</code>
                </dd>
              </div>
              <div>
                <dt>Token</dt>
                <dd>
                  <code>{selected.id}</code>
                </dd>
              </div>
              <div>
                <dt>现象</dt>
                <dd>{selected.flags?.join(" / ") || "无"}</dd>
              </div>
              <div>
                <dt>语调 / 重音</dt>
                <dd>
                  {selected.tone ?? "neutral"} / {selected.stress ?? "none"}
                </dd>
              </div>
            </dl>
          ) : (
            <p className="empty-note">token 只携带锚点与特征；播放器决定如何 seek。</p>
          )}

          <div className="layer-legend">
            <p className="eyebrow">SEVEN ENCODINGS</p>
            {(Object.keys(LAYER_LABELS) as LayerId[]).map((id) => (
              <div key={id} className="legend-row">
                <span className={`legend-swatch legend-${id}`} />
                <span>{LAYER_LABELS[id]}</span>
                <b>{layers?.[id] ? "on" : "off"}</b>
              </div>
            ))}
          </div>

          <p className="panel-footnote">
            折叠、层切换、模式与锚点点击会批量写入 <code>core.activity_events</code>；事件以
            <code>client_event_id</code> 去重，匿名会话同样可用。
          </p>
        </aside>
      </div>
    </div>
  );
}

function SubtitlesReadingMargin({ module }: SlotComponentProps) {
  return (
    <aside className="reading-margin-card">
      <p className="eyebrow">SUBTITLES PACKAGE</p>
      <b>RenderDocument v1.0.0</b>
      <p>听力播放器与阅读三层占位共用同一渲染包；当前插槽由 {module.id} 模块提供。</p>
      <p className="chip chip-quiet">fold · layer · anchor</p>
    </aside>
  );
}

export const subtitlesModule: ModuleDefinition = {
  id: "subtitles",
  version: "0.3.0",
  kind: "support",
  status: "mvp",
  nav: { label: "字幕", english: "Subtitles", order: 50 },
  requires: ["listening"],
  Component: SubtitlesPage,
  slots: [{ id: "reading.margin", component: SubtitlesReadingMargin, priority: 30 }],
};
