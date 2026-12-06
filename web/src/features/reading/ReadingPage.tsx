import { useEffect, useMemo, useState } from "react";
import { CapabilityCard } from "../../core/CapabilityCard";
import { api } from "../../core/api";
import type { Capability, ReadingPassage } from "../../core/types";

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
