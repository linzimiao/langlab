import { useEffect, useMemo, useState } from "react";
import { CapabilityCard } from "../../core/CapabilityCard";
import { anonymousId } from "../../core/anonymous";
import { api } from "../../core/api";
import { Slot } from "../../core/modules/Slot";
import type { Capability, ReadingPassage } from "../../core/types";
import {
  LayerControls,
  SubtitleRenderer,
  buildReadingDemoDocuments,
  defaultCollapsedGroups,
  defaultLayerState,
  formatMs,
  toggleLayer,
  useSubtitleTelemetry,
  type FoldGroup,
  type LayerId,
  type LayerState,
  type RenderToken,
} from "../../packages/subtitles";

interface Props {
  capability?: Capability;
}

interface Line {
  speaker: string | null;
  text: string;
}

function parseBody(body: string): Line[] {
  return body
    .split("\n")
    .map((raw) => raw.trim())
    .filter(Boolean)
    .map((raw) => {
      const match = raw.match(/^([^:：]{1,40})[:：]\s*(.+)$/);
      if (!match) return { speaker: null, text: raw };
      return { speaker: match[1], text: match[2] };
    });
}

export function ReadingPage({ capability }: Props) {
  const [passages, setPassages] = useState<ReadingPassage[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [fontSize, setFontSize] = useState<"normal" | "large">("normal");
  const anon = useMemo(() => anonymousId(), []);
  const telemetry = useSubtitleTelemetry(anon, null);
  const demoDocuments = useMemo(() => buildReadingDemoDocuments(), []);
  const [layer, setLayer] = useState<"faithful" | "clean" | "rewritten">("faithful");
  const [subtitleLayers, setSubtitleLayers] = useState<LayerState>(() => defaultLayerState(demoDocuments.faithful));
  const [collapsed, setCollapsed] = useState<string[]>(() => defaultCollapsedGroups(demoDocuments.faithful));
  const [selectedToken, setSelectedToken] = useState<RenderToken | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .readingPassages()
      .then((items) => {
        if (cancelled) return;
        setPassages(items);
        setSelectedId(items[0]?.id ?? null);
      })
      .catch((cause: unknown) => {
        if (!cancelled) setError(cause instanceof Error ? cause.message : "加载阅读材料失败");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const selected = useMemo(
    () => passages.find((passage) => passage.id === selectedId) ?? null,
    [passages, selectedId],
  );
  const lines = useMemo(() => (selected ? parseBody(selected.body) : []), [selected]);
  const wordCount = useMemo(() => (selected ? selected.body.split(/\s+/).filter(Boolean).length : 0), [selected]);
  const activeDocument = demoDocuments[layer];

  const changeLayer = (next: "faithful" | "clean" | "rewritten") => {
    setLayer(next);
    setCollapsed(defaultCollapsedGroups(demoDocuments[next]));
    setSelectedToken(null);
    telemetry.track(
      "subtitle_mode",
      {
        mode: next,
        document_id: demoDocuments[next].document_id,
        surface: "reading-placeholder",
      },
      {
        content_item_id: demoDocuments[next].source_id,
        variant: next,
        model_version: next === "rewritten" ? "reading-demo-rules-v1" : null,
      },
    );
  };

  const changeSubtitleLayer = (id: LayerId) => {
    const next = toggleLayer(subtitleLayers, id);
    setSubtitleLayers(next);
    telemetry.track(
      "subtitle_layer",
      {
        layer_id: id,
        enabled: next[id],
        document_id: activeDocument.document_id,
        surface: "reading-placeholder",
      },
      {
        content_item_id: activeDocument.source_id,
        variant: layer,
      },
    );
  };

  const toggleFold = (group: FoldGroup) => {
    const isCollapsed = collapsed.includes(group.id);
    setCollapsed(isCollapsed ? collapsed.filter((id) => id !== group.id) : [...collapsed, group.id]);
    telemetry.track(
      "subtitle_fold",
      {
        group_id: group.id,
        kind: group.kind,
        collapsed: !isCollapsed,
        document_id: activeDocument.document_id,
        surface: "reading-placeholder",
      },
      {
        content_item_id: activeDocument.source_id,
        annotation_id: group.id,
        variant: layer,
      },
    );
  };

  const clickToken = (token: RenderToken) => {
    setSelectedToken(token);
    telemetry.track(
      "subtitle_anchor_click",
      {
        document_id: activeDocument.document_id,
        token_id: token.id,
        alignment_unit_id: token.anchor.alignment_unit_id,
        start_ms: token.start_ms,
        end_ms: token.end_ms,
        source_module: activeDocument.source_module,
        surface: "reading-placeholder",
      },
      {
        content_item_id: activeDocument.source_id,
        annotation_id: token.id,
        variant: layer,
      },
    );
  };

  const layerLabel: Record<typeof layer, string> = {
    faithful: "忠实（含填充与修正）",
    clean: "清洗（去掉填充与自我修正）",
    rewritten: "书面改写（词形与语序调整）",
  };

  return (
    <div className="domain-page">
      <header className="page-hero">
        <div className="hero-copy">
          <p className="eyebrow">READING · PHASE 2</p>
          <h1>阅读：从逐字稿走向精读</h1>
          <p className="hero-summary">
            阅读板块直接复用听力逐字稿生成分级读物，验证「一份素材、四种训练」的内容复用链路。
            批注、生词本与理解题将在阶段 2 接入；当前先打通数据契约与阅读界面。
          </p>
          <div className="hero-meta">
            <span className="chip">来源：{selected?.source ?? "derived"}</span>
            <span className="chip chip-quiet">{selected?.level ?? "B1"} 难度</span>
            <span className="chip chip-quiet">{wordCount} 词</span>
          </div>
        </div>
      </header>

      <CapabilityCard
        capability={capability}
        title="Reading 领域服务"
        description="passages · 分级读物 · 批注与理解题待接入"
      />

      <section className="panel reading-subtitles">
        <header className="panel-head">
          <div>
            <p className="eyebrow">SHARED SUBTITLE PACKAGE · RENDERDOCUMENT v1.0.0</p>
            <h3>同一字幕包 · 忠实 / 清洗 / 书面改写</h3>
            <p className="panel-lede">
              阅读页不重新实现字幕渲染：它加载同一个前端包，用占位数据验证三层切换、折叠与锚点交互；
              真实改写数据将在后续阶段由 reading 模块提供。
            </p>
          </div>
          <div className="layer-switch" role="group" aria-label="阅读文本层">
            {(["faithful", "clean", "rewritten"] as const).map((item) => (
              <button
                key={item}
                type="button"
                className={layer === item ? "mode-btn active" : "mode-btn"}
                onClick={() => changeLayer(item)}
              >
                {item === "faithful" ? "忠实" : item === "clean" ? "清洗" : "书面改写"}
              </button>
            ))}
          </div>
        </header>

        <LayerControls layers={subtitleLayers} onToggle={changeSubtitleLayer} />
        <SubtitleRenderer
          document={activeDocument}
          mode={layer}
          layers={subtitleLayers}
          collapsedGroups={collapsed}
          showStats
          onTokenClick={clickToken}
          onFoldToggle={toggleFold}
        />
        <div className="reading-subtitle-foot">
          <span className="chip chip-quiet">{layerLabel[layer]}</span>
          {selectedToken ? (
            <span className="chip">
              锚点 {formatMs(selectedToken.start_ms)} · {selectedToken.text}
            </span>
          ) : (
            <span className="hint">点击任意 token 查看占位锚点；折叠标签可展开填充词与自我修正。</span>
          )}
          {telemetry.error ? <span className="tracker-error">字幕事件暂不可用：{telemetry.error}</span> : null}
        </div>
      </section>

      <div className="split-grid">
        <section className="panel reader-panel">
          <header className="panel-head">
            <div>
              <p className="eyebrow">READING PASSAGES</p>
              <h3>可读材料</h3>
            </div>
            <div className="reader-tools">
              <button
                type="button"
                className="mode-btn"
                onClick={() => setFontSize(fontSize === "normal" ? "large" : "normal")}
              >
                {fontSize === "normal" ? "大字" : "标准"}
              </button>
              <span className="chip chip-quiet">{passages.length} 篇</span>
            </div>
          </header>

          {error ? <p className="empty-note">{error}</p> : null}
          {!error && passages.length === 0 ? (
            <p className="empty-note">暂无阅读材料。运行 make seed-domains 后会从 Segment 01 生成一篇精读。</p>
          ) : null}

          {passages.length > 1 ? (
            <div className="reader-tabs">
              {passages.map((passage) => (
                <button
                  key={passage.id}
                  type="button"
                  className={passage.id === selectedId ? "reader-tab active" : "reader-tab"}
                  onClick={() => setSelectedId(passage.id)}
                >
                  {passage.title}
                </button>
              ))}
            </div>
          ) : null}

          {selected ? (
            <article className={fontSize === "large" ? "reader-body large" : "reader-body"}>
              <h2>{selected.title}</h2>
              <p className="reader-meta">
                {selected.language.toUpperCase()} · {selected.level ?? "未分级"} · 来源 {selected.source}
              </p>
              {lines.map((line, index) => (
                <p key={`${line.speaker ?? "line"}-${index}`} className="reader-line">
                  {line.speaker ? <span className="reader-speaker">{line.speaker}</span> : null}
                  <span lang="en">{line.text}</span>
                </p>
              ))}
            </article>
          ) : null}
        </section>

        <aside className="panel">
          <Slot id="reading.margin" />
          <p className="eyebrow">READING METHOD</p>
          <h3>把听力材料读成自己的</h3>
          <ol className="step-list">
            <li>
              <b>顺读</b>
              <span>先不看生词，用 3 分钟读完，确认自己抓住了主要事件。</span>
            </li>
            <li>
              <b>回听</b>
              <span>遇到读不顺的句子，回到听力板块循环原声，对齐声音与拼写。</span>
            </li>
            <li>
              <b>摘录</b>
              <span>把值得复用的语块记入生词本（阶段 2 提供 lexemes / phrases 写入）。</span>
            </li>
            <li>
              <b>复述</b>
              <span>合上原文，用写作板块的复述任务检验是否真正吸收。</span>
            </li>
          </ol>
          <p className="panel-footnote">
            数据链路：阅读正文来自 <code>reading.passages</code>，通过 <code>segment_id</code> 与听力素材、
            逐字稿和写作提示保持同源。
          </p>
        </aside>
      </div>
    </div>
  );
}
