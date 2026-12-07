import { useEffect, useMemo, useRef, useState } from "react";
import { CapabilityCard } from "../../core/CapabilityCard";
import { anonymousId } from "../../core/anonymous";
import { api, type ReadingRender } from "../../core/api";
import { useLanguage } from "../../core/i18n";
import { Slot } from "../../core/modules/Slot";
import type {
  Capability,
  GuidanceAnchor,
  ReadingComparison,
  ReadingDocumentDetail,
  ReadingDocumentSummary,
  ReadingFoldGroup,
  ReadingLayer,
} from "../../core/types";
import { useGuidance } from "../../features/guidance/GuidanceProvider";
import { GuidanceAnchorButton } from "../../features/guidance/GuidanceAnchorButton";
import { OnboardingCard } from "../../features/onboarding/OnboardingCard";
import { useOnboarding } from "../../features/onboarding/useOnboarding";
import { clearWritingJump, readWritingJump, type WritingJump } from "../../features/writing/sourceJump";
import {
  LayerControls,
  SubtitleRenderer,
  defaultLayerState,
  formatMs,
  toggleLayer,
  type FoldGroup,
  type LayerId,
  type LayerState,
  type RenderToken,
} from "../../packages/subtitles";
import { useMediaPlayer } from "../../core/useMediaPlayer";
import { PlayerControls } from "../../core/PlayerControls";
import { activateSeek, nudgeSeek, rangeFromComparison, rangeFromReadingFold, rangeFromToken } from "../../core/seek";
import {
  READING_LAYERS,
  TEXT_FOLD_KINDS,
  buildFoldTree,
  defaultCollapsedForLayer,
  groupsBySentence,
  toggleId,
  type FoldNode,
} from "./reading";
import { useReadingTelemetry } from "./telemetry";

interface Props {
  capability?: Capability;
}

const LAYER_LABEL_KEY: Record<ReadingLayer, string> = {
  faithful: "reading.mode.faithful",
  clean: "reading.mode.clean",
  written: "reading.mode.rewritten",
};

const LAYER_HINT_KEY: Record<ReadingLayer, string> = {
  faithful: "reading.hint.faithful",
  clean: "reading.hint.clean",
  written: "reading.hint.written",
};

const EMPTY_RENDERS: Record<ReadingLayer, ReadingRender | null> = {
  faithful: null,
  clean: null,
  written: null,
};

type FoldScope = "text" | "syntax" | "all";

const FOLD_SCOPE_LABELS: Record<FoldScope, string> = {
  text: "文本折叠",
  syntax: "句法层级",
  all: "全部",
};

function FoldTreeItem({
  node,
  collapsed,
  tokens,
  onToggle,
  onSeek,
  activeId,
  depth,
}: {
  node: FoldNode;
  collapsed: ReadonlySet<string>;
  tokens: Map<string, RenderToken>;
  onToggle: (group: ReadingFoldGroup) => void;
  onSeek: (group: ReadingFoldGroup) => void;
  activeId: string | null;
  depth: number;
}) {
  const group = node.group;
  const isCollapsed = collapsed.has(group.id);
  const memberText = group.member_token_ids
    .slice(0, 8)
    .map((tokenId) => tokens.get(tokenId)?.text)
    .filter(Boolean)
    .join(" ");
  return (
    <li className="fold-tree-item" style={{ marginLeft: depth === 0 ? 0 : 12 }}>
      <div className={group.id === activeId ? "fold-node-row active" : "fold-node-row"}>
        <button
          type="button"
          className={isCollapsed ? "fold-node collapsed" : "fold-node"}
          data-fold-group={group.id}
          data-fold-kind={group.kind}
          aria-expanded={!isCollapsed}
          onClick={() => onToggle(group)}
          title={memberText || group.label}
        >
          <span className="fold-arrow" aria-hidden="true">
            {isCollapsed ? "▸" : "▾"}
          </span>
          <span className={`fold-kind fold-kind-${group.kind}`}>{group.kind}</span>
          <span className="fold-label">{group.label}</span>
          <span className="fold-meta">
            {group.member_token_ids.length} token · {formatMs(group.start_ms)}–{formatMs(group.end_ms)}
          </span>
        </button>
        <button
          type="button"
          className="fold-seek"
          onClick={() => onSeek(group)}
          aria-label={`跳到${group.label}并循环`}
          title={`跳到 ${formatMs(group.start_ms)} 并循环`}
        >
          ↦
        </button>
      </div>
      {group.expanded_text ? <p className="fold-expanded">展开：{group.expanded_text}</p> : null}
      {memberText ? <p className="fold-members">{memberText}{group.member_token_ids.length > 8 ? " …" : ""}</p> : null}
      {node.children.length > 0 ? (
        <ul className="fold-tree">
          {node.children.map((child) => (
            <FoldTreeItem
              key={child.group.id}
              node={child}
              collapsed={collapsed}
              tokens={tokens}
              onToggle={onToggle}
              onSeek={onSeek}
              activeId={activeId}
              depth={depth + 1}
            />
          ))}
        </ul>
      ) : null}
    </li>
  );
}

export function ReadingPage({ capability }: Props) {
  const guidance = useGuidance();
  const { t, format, contentLanguage } = useLanguage();
  const [documents, setDocuments] = useState<ReadingDocumentSummary[]>([]);
  const [documentId, setDocumentId] = useState<string | null>(null);
  const onboarding = useOnboarding("reading", documentId);
  const [detail, setDetail] = useState<ReadingDocumentDetail | null>(null);
  const [groups, setGroups] = useState<ReadingFoldGroup[]>([]);
  const [renders, setRenders] = useState<Record<ReadingLayer, ReadingRender | null>>(EMPTY_RENDERS);
  const [layer, setLayer] = useState<ReadingLayer>("faithful");
  const [collapsedByLayer, setCollapsedByLayer] = useState<Record<ReadingLayer, string[]>>({
    faithful: [],
    clean: [],
    written: [],
  });
  const [subtitleLayers, setSubtitleLayers] = useState<LayerState | null>(null);
  const [selectedToken, setSelectedToken] = useState<RenderToken | null>(null);
  const [foldScope, setFoldScope] = useState<FoldScope>("text");
  const [comparison, setComparison] = useState<ReadingComparison | null>(null);
  const [comparisonOpen, setComparisonOpen] = useState(false);
  const [fontSize, setFontSize] = useState<"normal" | "large">("normal");
  const [captionsVisible, setCaptionsVisible] = useState(true);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [comparisonError, setComparisonError] = useState<string | null>(null);
  const anon = useMemo(() => anonymousId(), []);
  const guidanceReplay = useRef<{ id: string; count: number }>({ id: "", count: 0 });
  const jumpRef = useRef<WritingJump | null>(readWritingJump("reading"));
  const pendingSeek = useRef<number | null>(null);
  const scrollTokenRef = useRef<string | null>(null);
  const playerShellRef = useRef<HTMLDivElement | null>(null);
  const telemetry = useReadingTelemetry(documentId, anon);

  const player = useMediaPlayer({
    videoUrl: detail?.media.video_url ?? null,
    audioUrl: detail?.media.audio_url ?? null,
    fallbackDuration: detail?.media.duration_seconds ?? 0,
  });

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    setDocumentId(null);
    setDetail(null);
    setGroups([]);
    setRenders(EMPTY_RENDERS);
    setSelectedToken(null);
    setComparison(null);
    setComparisonOpen(false);
    api
      .readingDocuments(contentLanguage)
      .then((items) => {
        if (cancelled) return;
        setDocuments(items);
        const jump = jumpRef.current;
        const preferred = jump ? items.find((item) => item.id === jump.content_item_id) : undefined;
        setDocumentId(preferred?.id ?? items[0]?.id ?? null);
        if (items.length === 0) setLoading(false);
      })
      .catch((cause: unknown) => {
        if (cancelled) return;
        setError(cause instanceof Error ? cause.message : "加载阅读文档失败");
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [contentLanguage]);

  useEffect(() => {
    if (!documentId) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    setDetail(null);
    setGroups([]);
    setRenders(EMPTY_RENDERS);
    setSelectedToken(null);
    setComparison(null);
    setComparisonOpen(false);
    setSubtitleLayers(null);
    Promise.all([
      api.readingDocument(documentId),
      api.readingFoldGroups(documentId),
      api.readingRender(documentId, "faithful"),
      api.readingRender(documentId, "clean"),
      api.readingRender(documentId, "written"),
    ])
      .then(([document, foldGroups, faithful, clean, written]) => {
        if (cancelled) return;
        setDetail(document);
        setGroups(foldGroups);
        setRenders({ faithful, clean, written });
        setSubtitleLayers(defaultLayerState(faithful));
        setCollapsedByLayer({
          faithful: defaultCollapsedForLayer(foldGroups, "faithful"),
          clean: defaultCollapsedForLayer(foldGroups, "clean"),
          written: defaultCollapsedForLayer(foldGroups, "written"),
        });
        setLoading(false);
        telemetry.track("document_open", {
          layer: "faithful",
          payload: {
            title: document.title,
            generation_version: document.generation_version,
            sentence_count: document.sentence_count,
          },
        });
      })
      .catch((cause: unknown) => {
        if (cancelled) return;
        setError(cause instanceof Error ? cause.message : "加载阅读文档失败");
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
    // telemetry.track is stable for the active document/anonymous id.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [documentId]);

  const render = renders[layer];
  const collapsed = collapsedByLayer[layer];

  useEffect(() => {
    const jump = jumpRef.current;
    if (!jump || !detail || detail.id !== jump.content_item_id) return;
    const tokens = renders.faithful?.tokens ?? [];
    if (tokens.length === 0) return;
    jumpRef.current = null;
    clearWritingJump();
    const token =
      tokens.find((item) => item.id === jump.anchor_id) ??
      (jump.sentence_id ? tokens.find((item) => item.sentence_id === jump.sentence_id) : undefined) ??
      (jump.start_ms !== null && jump.start_ms !== undefined
        ? tokens.find((item) => Math.abs(item.start_ms - jump.start_ms!) < 900)
        : undefined) ??
      null;
    if (!token) return;
    setLayer("faithful");
    setSelectedToken(token);
    pendingSeek.current = token.start_ms;
    scrollTokenRef.current = token.id;
  }, [detail, renders.faithful]);

  useEffect(() => {
    const tokenId = scrollTokenRef.current;
    if (!tokenId || selectedToken?.id !== tokenId) return;
    scrollTokenRef.current = null;
    window.requestAnimationFrame(() => {
      const node = document.querySelector<HTMLElement>(`[data-token="${tokenId}"]`);
      const container = node?.closest<HTMLElement>(".subtitle-renderer");
      if (!node || !container) return;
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
        behavior: "auto",
      });
    });
  }, [selectedToken]);

  useEffect(() => {
    if (pendingSeek.current === null || !detail || player.duration <= 0) return;
    const ms = pendingSeek.current;
    pendingSeek.current = null;
    player.seek(ms / 1000, { play: false });
  }, [detail, player.duration, player.seek]);

  const tokenAnchor = (token: RenderToken): GuidanceAnchor => ({
    type: "token",
    id: token.id,
    sentence_id: token.sentence_id,
    text: token.text,
    start_ms: token.start_ms,
    end_ms: token.end_ms,
    annotation_id: token.id,
  });

  useEffect(() => {
    if (!detail) return;
    const token = selectedToken ?? render?.tokens.find((item) => !item.omitted) ?? null;
    guidance.configure({
      moduleId: "reading",
      contentItemId: detail.id,
      anchor: token ? tokenAnchor(token) : null,
      layer,
      foldState: {
        collapsed_groups: collapsed,
        subtitle_layers: subtitleLayers,
        font_size: fontSize,
      },
    });
  }, [
    detail,
    selectedToken,
    render,
    layer,
    collapsed,
    subtitleLayers,
    fontSize,
    guidance.configure,
  ]);

  const tokenIndex = useMemo(() => {
    const map = new Map<string, RenderToken>();
    for (const token of render?.tokens ?? []) map.set(token.id, token);
    return map;
  }, [render]);

  const activeToken = useMemo(() => {
    if (!render) return null;
    const ms = player.time * 1000;
    return render.tokens.find((token) => token.start_ms <= ms && ms < token.end_ms) ?? null;
  }, [render, player.time]);

  const activeTokenId = activeToken?.id ?? null;

  const activeGroupId = useMemo(() => {
    const ms = player.time * 1000;
    let best: ReadingFoldGroup | null = null;
    for (const group of groups) {
      if (group.start_ms > ms || ms >= group.end_ms) continue;
      if (!best || group.end_ms - group.start_ms < best.end_ms - best.start_ms) best = group;
    }
    return best?.id ?? null;
  }, [groups, player.time]);

  const filteredGroups = useMemo(() => {
    if (foldScope === "all") return groups;
    if (foldScope === "text") return groups.filter((group) => TEXT_FOLD_KINDS.has(group.kind));
    return groups.filter((group) => group.kind === "syntax");
  }, [groups, foldScope]);

  const sentenceGroups = useMemo(() => groupsBySentence(filteredGroups), [filteredGroups]);
  const collapsedSet = useMemo(() => new Set(collapsed), [collapsed]);

  const changeLayer = (next: ReadingLayer) => {
    if (next === layer) return;
    setLayer(next);
    setSelectedToken(null);
    telemetry.track("layer_switch", {
      layer: next,
      payload: { from: layer, to: next },
    });
  };

  const changeSubtitleLayer = (id: LayerId) => {
    if (!subtitleLayers) return;
    setSubtitleLayers(toggleLayer(subtitleLayers, id));
  };

  const toggleGroup = (group: ReadingFoldGroup) => {
    const nextCollapsed = !collapsed.includes(group.id);
    setCollapsedByLayer((current) => ({
      ...current,
      [layer]: toggleId(current[layer], group.id),
    }));
    telemetry.track("fold_toggle", {
      layer,
      fold_group_id: group.id,
      sentence_id: group.sentence_id,
      annotation_id: group.id,
      payload: { collapsed: nextCollapsed, kind: group.kind, level: group.level },
    });
  };

  const toggleFoldChip = (group: FoldGroup) => {
    const extended = groups.find((item) => item.id === group.id);
    toggleGroup(
      extended ?? {
        ...group,
        leader_token_id: group.leader_token_id ?? null,
        expanded_text: group.expanded_text ?? null,
        parent_group_id: null,
        level: "token",
        sentence_id: "",
        sentence_ordinal: 0,
        start_ms: 0,
        end_ms: 0,
        expand_mode: "hide",
      },
    );
  };

  const seekFoldChip = (group: FoldGroup) => {
    const extended = groups.find((item) => item.id === group.id);
    if (extended) seekGroup(extended);
  };

  const trackSeek = (
    ms: number,
    source: "token" | "sentence" | "scrub" | "fold" | "comparison",
    payload: Record<string, unknown> = {},
  ) => {
    telemetry.track("seek", {
      layer,
      position_ms: Math.max(0, Math.round(ms)),
      payload: { source, ...payload },
    });
  };

  const seekToMs = (ms: number, source: "token" | "sentence" | "scrub" | "fold" | "comparison") => {
    if (source === "scrub") player.seek(ms / 1000, { play: false, loop: null });
    else player.seek(ms / 1000, { play: true });
    trackSeek(ms, source);
  };

  const clickToken = (token: RenderToken) => {
    setSelectedToken(token);
    activateSeek(player, rangeFromToken(token), { play: true });
    trackSeek(token.start_ms, "token", { surface: token.text });
    const repeats = guidanceReplay.current.id === token.id ? guidanceReplay.current.count + 1 : 1;
    guidanceReplay.current = { id: token.id, count: repeats };
    if (repeats >= 2) {
      void guidance.evaluateHint(
        [{ kind: "replay", value: repeats, at_ms: token.start_ms }],
        tokenAnchor(token),
      );
    }
    telemetry.track("token_click", {
      layer,
      token_id: token.id,
      sentence_id: token.sentence_id,
      annotation_id: token.id,
      start_ms: token.start_ms,
      end_ms: token.end_ms,
      payload: { surface: token.text, anchor: token.anchor.alignment_unit_id },
    });
  };

  const seekGroup = (group: ReadingFoldGroup) => {
    activateSeek(player, rangeFromReadingFold(group), { play: true });
    trackSeek(group.start_ms, "fold", { kind: group.kind });
    const leader = group.leader_token_id ? tokenIndex.get(group.leader_token_id) : undefined;
    setSelectedToken(leader ?? null);
  };

  const seekComparison = (sentence: ReadingComparison["sentences"][number]) => {
    activateSeek(player, rangeFromComparison(sentence), { play: true });
    trackSeek(sentence.start_ms, "comparison", { ordinal: sentence.ordinal });
  };

  const openComparison = () => {
    const next = !comparisonOpen;
    setComparisonOpen(next);
    if (!next) return;
    telemetry.track("comparison_open", { layer, payload: { open: true } });
    if (!comparison && documentId) {
      setComparisonError(null);
      api
        .readingComparison(documentId)
        .then(setComparison)
        .catch((cause: unknown) =>
          setComparisonError(cause instanceof Error ? cause.message : "加载对照视图失败"),
        );
    }
  };

  const expandAll = (collapse: boolean) => {
    const ids = filteredGroups.map((group) => group.id);
    setCollapsedByLayer((current) => ({
      ...current,
      [layer]: collapse ? ids : [],
    }));
  };

  const showWorkbench = loading || Boolean(detail);

  return (
    <div className="domain-page study-page">
      <header className="page-hero study-hero">
        <div className="hero-copy">
          <p className="eyebrow">READING · V0.4 STAGE 4</p>
          <h1>{t("page.reading.title")}</h1>
          <p className="hero-summary">
            {t("page.reading.subtitle")} {t("page.reading.summary")}
          </p>
          <div className="hero-meta">
            {detail ? (
              <>
                <span className="chip">
                  {format("reading.source", { source: detail.source_kind })}
                </span>
                <span className="chip chip-quiet">
                  {format("reading.difficulty", { level: detail.level ?? "B1" })}
                </span>
                <span className="chip chip-quiet">
                  {format("reading.tokens", { count: detail.token_count })}
                </span>
                <span className="chip chip-quiet">
                  {format("reading.fold_groups", { count: detail.fold_group_count })}
                </span>
                <span className="chip chip-quiet">{detail.generation_version ?? "—"}</span>
              </>
            ) : (
              <span className="chip chip-quiet">
                {t("language.content_language")}: {contentLanguage}
              </span>
            )}
          </div>
        </div>
      </header>

      <OnboardingCard moduleId="reading" controller={onboarding} />

      <details className="study-meta-drawer study-contract-drawer" data-testid="reading-contract">
        <summary>
          <span className="eyebrow">DOMAIN CONTRACT · 模块边界</span>
          <span>能力清单、成熟度与数据表</span>
        </summary>
        <CapabilityCard
          capability={capability}
          title={t("reading.domain_title")}
          description={t("reading.domain_description")}
        />
      </details>

      {documents.length > 1 ? (
        <div className="reader-tabs">
          {documents.map((document) => (
            <button
              key={document.id}
              type="button"
              className={document.id === documentId ? "reader-tab active" : "reader-tab"}
              onClick={() => setDocumentId(document.id)}
            >
              {document.title}
            </button>
          ))}
        </div>
      ) : null}

      {error ? <p className="empty-note">{error}</p> : null}
      {!error && !loading && documents.length === 0 ? (
        <p className="empty-note">
          {format("language.content_empty_language", { language: contentLanguage })}
        </p>
      ) : null}

      {showWorkbench ? (
      <section
        className="panel reading-subtitles reading-workbench"
        data-layer={layer}
        data-document={documentId ?? ""}
      >
        <header className="panel-head">
          <div>
            <p className="eyebrow">REAL DATA · RENDERDOCUMENT v1.0.0</p>
            <h3>{detail?.title ?? t("page.reading.title")}</h3>
            <p className="panel-lede">{t(LAYER_HINT_KEY[layer])}</p>
          </div>
          <div className="layer-switch" role="group" aria-label={t("reading.layer_label")}>
            {READING_LAYERS.map((item) => (
              <button
                key={item}
                type="button"
                className={layer === item ? "mode-btn active" : "mode-btn"}
                data-layer-button={item}
                onClick={() => changeLayer(item)}
              >
                {t(LAYER_LABEL_KEY[item])}
              </button>
            ))}
          </div>
        </header>

        {loading ? (
          <p className="empty-note">{t("reading.loading")}</p>
        ) : null}

        {!loading && detail ? (
          <>
            <div className="reading-stage">
              <div className="reading-media-column">
                <div className="reading-player-shell" ref={playerShellRef}>
                  <div className="reading-media-frame" data-testid="reading-media">
                    {detail.media.video_url ? (
                      <video
                        ref={player.videoRef}
                        src={detail.media.video_url}
                        poster={detail.media.poster_url ?? undefined}
                        playsInline
                        preload="metadata"
                        onClick={player.toggle}
                      />
                    ) : (
                      <>
                        <audio ref={player.audioRef} src={detail.media.audio_url ?? undefined} preload="metadata" />
                        <div className="reading-audio-cover">
                          <span>音频模式</span>
                          <b>{detail.title}</b>
                        </div>
                      </>
                    )}
                    {captionsVisible && activeToken ? (
                      <div className="stage-subtitle reading-stage-subtitle">
                        <button
                          type="button"
                          className="stage-subtitle-token"
                          onClick={() => clickToken(activeToken)}
                          title={`${formatMs(activeToken.start_ms)} – ${formatMs(activeToken.end_ms)} · 点击定位并循环`}
                        >
                          {activeToken.text}
                        </button>
                      </div>
                    ) : null}
                  </div>
                  <PlayerControls
                    player={player}
                    compact
                    onToggle={player.toggle}
                    onNudge={(delta) => nudgeSeek(player, delta)}
                    onScrub={(seconds) => seekToMs(seconds * 1000, "scrub")}
                    onRate={player.setRate}
                    onLoopToggle={player.setLoopEnabled}
                    onClearLoop={player.clearLoop}
                    captions={{ visible: captionsVisible, onToggle: () => setCaptionsVisible((visible) => !visible) }}
                    fullscreenRef={playerShellRef}
                  />
                </div>
                <p className="reading-license">
                  {detail.source_url ? (
                    <a href={detail.source_url} target="_blank" rel="noreferrer">
                      Bilibili 原视频
                    </a>
                  ) : null}{" "}
                  · 非商业演示，原文版权归原作者；{detail.license_note ?? "仅作本地学习语料"}。
                </p>
              </div>

              <div className={`reading-text-column ${fontSize === "large" ? "reading-text-large" : ""}`}>
                <div className="reading-text-toolbar">
                  {subtitleLayers ? (
                    <LayerControls layers={subtitleLayers} onToggle={changeSubtitleLayer} />
                  ) : null}
                  <div className="reader-tools">
                    <button
                      type="button"
                      className="mode-btn"
                      onClick={() => setFontSize(fontSize === "normal" ? "large" : "normal")}
                    >
                      {fontSize === "normal" ? "大字" : "标准"}
                    </button>
                    <span className="chip chip-quiet">
                      {render?.stats.tokens ?? 0} token · {render?.stats.visible_tokens ?? 0} 可见
                    </span>
                  </div>
                </div>

                {render ? (
                  <SubtitleRenderer
                    document={render}
                    layers={subtitleLayers ?? undefined}
                    collapsedGroups={collapsed}
                    activeTokenId={selectedToken?.id ?? activeTokenId}
                    showStats={false}
                    onTokenClick={clickToken}
                    onFoldToggle={toggleFoldChip}
                    onFoldSeek={seekFoldChip}
                  />
                ) : (
                  <p className="empty-note">该层尚未生成。</p>
                )}

                <div className="reading-subtitle-foot">
                  <span className="chip chip-quiet">{t(LAYER_LABEL_KEY[layer])}</span>
                  {selectedToken ? (
                    <span className="chip" data-testid="reading-selected-token">
                      锚点 {formatMs(selectedToken.start_ms)} · {selectedToken.text} ·{" "}
                      {layer === "faithful"
                        ? selectedToken.text
                        : layer === "clean"
                          ? selectedToken.clean_text ?? "（已隐藏）"
                          : selectedToken.written_text ?? "（已隐藏）"}
                    </span>
                  ) : (
                    <span className="hint">点击任意 token 精准 seek；折叠标签可展开填充词、修正与缩略。</span>
                  )}
                  {selectedToken ? <GuidanceAnchorButton anchor={tokenAnchor(selectedToken)} /> : null}
                  {detail.corrections_applied > 0 ? (
                    <span className="chip chip-quiet">已应用 {detail.corrections_applied} 条校正</span>
                  ) : null}
                  {telemetry.error ? (
                    <span className="tracker-error">阅读事件暂不可用：{telemetry.error}</span>
                  ) : null}
                </div>
              </div>
            </div>

            <div className="reading-annotations">
              <aside className="panel reading-fold-panel">
                <header className="panel-head">
                  <div>
                    <p className="eyebrow">FOLD GROUPS · 任意层级</p>
                    <h3>折叠组</h3>
                  </div>
                  <div className="reader-tools">
                    <button type="button" className="mode-btn" onClick={() => expandAll(false)}>
                      全部展开
                    </button>
                    <button type="button" className="mode-btn" onClick={() => expandAll(true)}>
                      全部收起
                    </button>
                  </div>
                </header>
                <div className="layer-switch fold-scope-switch" role="group" aria-label="折叠组范围">
                  {(Object.keys(FOLD_SCOPE_LABELS) as FoldScope[]).map((scope) => (
                    <button
                      key={scope}
                      type="button"
                      className={foldScope === scope ? "mode-btn active" : "mode-btn"}
                      onClick={() => setFoldScope(scope)}
                    >
                      {FOLD_SCOPE_LABELS[scope]}
                    </button>
                  ))}
                </div>
                {sentenceGroups.length === 0 ? (
                  <p className="empty-note">当前范围没有折叠组。</p>
                ) : (
                  <div className="fold-scroll">
                    {sentenceGroups.map((item) => (
                      <section className="fold-sentence" key={item.sentenceId}>
                        <header className="fold-sentence-head">
                          <span>第 {item.ordinal} 句</span>
                          <span className="chip chip-quiet">{item.groups.length} 组</span>
                        </header>
                        <ul className="fold-tree">
                          {buildFoldTree(item.groups).map((node) => (
                            <FoldTreeItem
                              key={node.group.id}
                              node={node}
                              collapsed={collapsedSet}
                              tokens={tokenIndex}
                              onToggle={toggleGroup}
                              onSeek={seekGroup}
                              activeId={activeGroupId}
                              depth={0}
                            />
                          ))}
                        </ul>
                      </section>
                    ))}
                  </div>
                )}
              </aside>

              <section className="panel reading-comparison">
                <header className="panel-head">
                  <div>
                    <p className="eyebrow">FAITHFUL / CLEAN / WRITTEN</p>
                    <h3>三层对照视图</h3>
                  </div>
                  <button
                    type="button"
                    className="mode-btn"
                    data-testid="toggle-comparison"
                    onClick={openComparison}
                  >
                    {comparisonOpen ? "收起对照" : "打开对照"}
                  </button>
                </header>
                {comparisonOpen ? (
                  comparisonError ? (
                    <p className="empty-note">{comparisonError}</p>
                  ) : !comparison ? (
                    <p className="empty-note">正在加载对照数据…</p>
                  ) : (
                    <>
                      <p className="panel-lede">
                        {comparison.stats.sentences} 句 · 忠实 {comparison.stats.faithful_tokens} token ·
                        清洗 {comparison.stats.clean_tokens} · 书面 {comparison.stats.written_tokens} ·
                        改写 {comparison.stats.paraphrases} 条
                      </p>
                      <div className="comparison-table-wrap">
                        <table className="comparison-table">
                          <thead>
                            <tr>
                              <th>#</th>
                              <th>忠实层</th>
                              <th>清洗层</th>
                              <th>书面改写层</th>
                              <th>替代表达</th>
                            </tr>
                          </thead>
                          <tbody>
                            {comparison.sentences.map((item) => (
                              <tr
                                key={item.sentence_id}
                                data-sentence-ordinal={item.ordinal}
                                className={
                                  player.time * 1000 >= item.start_ms && player.time * 1000 < item.end_ms
                                    ? "comparison-row active"
                                    : "comparison-row"
                                }
                              >
                                <td>
                                  <button
                                    type="button"
                                    className="comparison-row-seek"
                                    onClick={() => seekComparison(item)}
                                    aria-label={`跳到第 ${item.ordinal} 句并循环`}
                                    title={`${formatMs(item.start_ms)} – ${formatMs(item.end_ms)} · 点击定位并循环`}
                                  >
                                    <b>{item.ordinal}</b>
                                    <span>{formatMs(item.start_ms)}</span>
                                  </button>
                                </td>
                                <td>{item.faithful_text}</td>
                                <td>{item.clean_text}</td>
                                <td>{item.written_text}</td>
                                <td>
                                  {item.paraphrases.length === 0 ? (
                                    <span className="comparison-none">—</span>
                                  ) : (
                                    <ul className="comparison-paraphrases">
                                      {item.paraphrases.map((paraphrase) => (
                                        <li key={paraphrase.id} data-scope={paraphrase.scope}>
                                          <b>{paraphrase.source_text || "句"}</b> →{" "}
                                          {paraphrase.replacement_text || "删除"}
                                          <span className="comparison-rationale">
                                            {paraphrase.rationale}
                                          </span>
                                        </li>
                                      ))}
                                    </ul>
                                  )}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </>
                  )
                ) : (
                  <p className="panel-lede">
                    打开后按句并列展示忠实、清洗与书面三层，并列出词 / 块 / 句级替代表达与理由；
                    点击任意句可跳转回听。
                  </p>
                )}
              </section>
            </div>
          </>
        ) : null}
      </section>
      ) : null}

      <details className="study-meta-drawer" data-testid="reading-details">
        <summary>
          <span className="eyebrow">READING METHOD · 详情</span>
          <span>三层怎么用与数据链路</span>
        </summary>
        <aside className="reading-method-panel">
          <Slot id="reading.margin" />
          <p className="eyebrow">READING METHOD</p>
          <h3>三层怎么用</h3>
        <ol className="step-list">
          <li>
            <b>1</b>
            <span>
              <strong>忠实层</strong>：先看真实口语，填充、修正、重复与连读都保留，token 时间戳与音视频对齐。
            </span>
          </li>
          <li>
            <b>2</b>
            <span>
              <strong>清洗层</strong>：展开缩略、隐藏口语噪声，词序不变；折叠组可随时展开查看被隐藏的内容。
            </span>
          </li>
          <li>
            <b>3</b>
            <span>
              <strong>书面层</strong>：查看词 / 块 / 句级替代表达；句级金标改写显示在对照视图的“替代表达”列。
            </span>
          </li>
          <li>
            <b>4</b>
            <span>
              <strong>回听验证</strong>：点击任意 token 或对照句，音频 / 视频会精准跳到对应时间锚点。
            </span>
          </li>
        </ol>
        <p className="panel-footnote">
          数据链路：<code>reading.documents</code> → <code>reading.tokens</code>（faithful / clean / written）
          → <code>reading.token_links</code>；同一段落复用 <code>core.alignment_units</code> 与{" "}
          <code>segment_id</code> 媒体。
        </p>
        </aside>
      </details>
    </div>
  );
}
