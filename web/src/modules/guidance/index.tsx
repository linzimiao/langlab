import { useEffect, useMemo, useState } from "react";
import { api } from "../../core/api";
import { CapabilityCard } from "../../core/CapabilityCard";
import { useLanguage } from "../../core/i18n";
import type {
  Capability,
  GuidanceConfidence,
  GuidanceKnowledgeEntry,
  GuidanceKnowledgeType,
  GuidanceLanguage,
} from "../../core/types";
import type { ModuleComponentProps, ModuleDefinition } from "../../core/modules/types";

const TYPES: { id: GuidanceKnowledgeType | "all"; zh: string; en: string }[] = [
  { id: "all", zh: "全部", en: "All" },
  { id: "word", zh: "单词", en: "Word" },
  { id: "chunk", zh: "语块", en: "Chunk" },
  { id: "grammar", zh: "语法", en: "Grammar" },
  { id: "phenomenon", zh: "发音现象", en: "Phenomenon" },
  { id: "structure", zh: "结构", en: "Structure" },
];

const CONFIDENCE: Record<GuidanceConfidence, { zh: string; en: string }> = {
  high: { zh: "高置信", en: "high" },
  medium: { zh: "中置信", en: "medium" },
  low: { zh: "低置信", en: "low" },
  uncertain: { zh: "不确定", en: "uncertain" },
};

const TYPE_LABEL: Record<GuidanceKnowledgeType, { zh: string; en: string }> = {
  word: { zh: "单词", en: "word" },
  chunk: { zh: "语块", en: "chunk" },
  grammar: { zh: "语法", en: "grammar" },
  phenomenon: { zh: "发音现象", en: "phenomenon" },
  structure: { zh: "结构", en: "structure" },
};

function text(value: unknown): string {
  if (value === null || value === undefined) return "";
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  return JSON.stringify(value);
}

function KnowledgeEntryCard({
  entry,
  language,
}: {
  entry: GuidanceKnowledgeEntry;
  language: GuidanceLanguage;
}) {
  const [open, setOpen] = useState(false);
  const confidence = CONFIDENCE[entry.confidence];
  const etymologyStatus = text(entry.etymology.status);
  return (
    <article className="guidance-kb-card" data-testid="guidance-kb-card" data-term={entry.term}>
      <header>
        <div className="guidance-kb-tags">
          <span className={`guidance-confidence ${entry.confidence}`}>{confidence[language]}</span>
          <span className="guidance-type">{TYPE_LABEL[entry.type][language]}</span>
          <span className="guidance-kb-lang">{entry.language}</span>
        </div>
        <h3>{entry.term}</h3>
        {entry.pronunciation ? <p className="guidance-pronunciation">{entry.pronunciation}</p> : null}
      </header>
      <p className="guidance-definition">{entry.definition}</p>
      <button type="button" className="guidance-link-btn" aria-expanded={open} onClick={() => setOpen((value) => !value)}>
        {open ? (language === "zh" ? "收起条目" : "Collapse") : language === "zh" ? "展开来源与词源" : "Sources & etymology"}
      </button>
      {open ? (
        <div className="guidance-kb-detail">
          {entry.definitions.length > 0 ? (
            <div>
              <b>{language === "zh" ? "释义" : "Definitions"}</b>
              <ul>
                {entry.definitions.map((definition, index) => (
                  <li key={index}>
                    <span lang={text(definition.language)}>{text(definition.text)}</span>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {Object.keys(entry.morphology).length > 0 ? (
            <p>
              <b>{language === "zh" ? "词根词缀" : "Morphology"}：</b>
              {Object.entries(entry.morphology)
                .map(([key, value]) => `${key}: ${text(value)}`)
                .join(" · ")}
            </p>
          ) : null}
          {entry.word_family.length > 0 ? (
            <p>
              <b>{language === "zh" ? "词族" : "Word family"}：</b>
              {entry.word_family.join(" · ")}
            </p>
          ) : null}
          {etymologyStatus ? (
            <p className={etymologyStatus.includes("uncertain") ? "guidance-caution" : ""}>
              <b>{language === "zh" ? "词源" : "Etymology"}：</b>
              {text(entry.etymology.origin) || "—"}
              {text(entry.etymology.note) ? ` · ${text(entry.etymology.note)}` : ""}
              {etymologyStatus.includes("uncertain")
                ? language === "zh"
                  ? "（资料不足，明确标为不确定，不编造）"
                  : " (explicitly uncertain, not fabricated)"
                : ""}
            </p>
          ) : null}
          {entry.synonyms.length > 0 ? (
            <p>
              <b>{language === "zh" ? "近义词" : "Synonyms"}：</b>
              {entry.synonyms.join(", ")}
            </p>
          ) : null}
          {entry.antonyms.length > 0 ? (
            <p>
              <b>{language === "zh" ? "反义词" : "Antonyms"}：</b>
              {entry.antonyms.join(", ")}
            </p>
          ) : null}
          {Object.keys(entry.register_culture).length > 0 ? (
            <p>
              <b>{language === "zh" ? "语域 / 文化" : "Register"}：</b>
              {text(entry.register_culture.register)} · {text(entry.register_culture.note)}
            </p>
          ) : null}
          {entry.usage_examples.length > 0 ? (
            <div>
              <b>{language === "zh" ? "用法例句" : "Examples"}</b>
              <ul>
                {entry.usage_examples.map((example, index) => (
                  <li key={index}>
                    <span lang="en">{text(example.text)}</span>
                    {text(example.translation) ? <small>{text(example.translation)}</small> : null}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          <div className="guidance-kb-sources">
            <b>{language === "zh" ? "来源" : "Sources"}</b>
            <ul>
              {entry.sources.map((source, index) => (
                <li key={index}>
                  {text(source.url) ? (
                    <a href={text(source.url)} target="_blank" rel="noreferrer noopener">
                      {text(source.label) || text(source.url)}
                    </a>
                  ) : (
                    text(source.label)
                  )}
                </li>
              ))}
            </ul>
          </div>
          {entry.evidence.length > 0 ? (
            <p className="guidance-kb-evidence">
              {language === "zh" ? "证据句" : "Evidence"}：
              {entry.evidence
                .map((item) => text(item.ordinal ?? item.text))
                .filter(Boolean)
                .join(" · ")}
            </p>
          ) : null}
        </div>
      ) : null}
    </article>
  );
}

function GuidancePage({ capability }: ModuleComponentProps) {
  const { t } = useLanguage();
  const [language, setLanguage] = useState<GuidanceLanguage>("zh");
  const [entries, setEntries] = useState<GuidanceKnowledgeEntry[]>([]);
  const [total, setTotal] = useState(0);
  const [type, setType] = useState<GuidanceKnowledgeType | "all">("all");
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [cap, setCap] = useState<Capability | undefined>(capability);

  useEffect(() => {
    let cancelled = false;
    api
      .guidanceKnowledge({ language, limit: 100 })
      .then((payload) => {
        if (cancelled) return;
        setEntries(payload.items);
        setTotal(payload.total);
        setLoading(false);
      })
      .catch((cause: unknown) => {
        if (cancelled) return;
        setError(cause instanceof Error ? cause.message : "知识库加载失败");
        setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [language]);

  useEffect(() => {
    if (capability) {
      setCap(capability);
      return;
    }
    let cancelled = false;
    api
      .capability("guidance")
      .then((payload) => {
        if (!cancelled) setCap(payload);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [capability]);

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return entries.filter((entry) => {
      if (type !== "all" && entry.type !== type) return false;
      if (!needle) return true;
      const haystack = [
        entry.term,
        entry.definition,
        ...entry.definitions.map((item) => text(item.text)),
        ...entry.synonyms,
      ]
        .join(" ")
        .toLowerCase();
      return haystack.includes(needle);
    });
  }, [entries, query, type]);

  const byType = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const entry of entries) counts[entry.type] = (counts[entry.type] ?? 0) + 1;
    return counts;
  }, [entries]);

  const uncertainCount = entries.filter((entry) => entry.confidence === "uncertain").length;

  return (
    <div className="domain-page guidance-page">
      <header className="page-hero">
        <div className="hero-copy">
          <p className="eyebrow">GUIDANCE · STAGE 5 MVP</p>
          <h1>引导：先看全局，再懂锚点，最后查词源</h1>
          <p className="hero-summary">
            听力、阅读、口语共用一套冻结快照：当前模块、素材、锚点、层级、折叠状态与最近一次尝试。
            解释默认中文，可切换英文；只有一条可执行建议，深度研究逐条标来源与置信度。
          </p>
          <div className="hero-meta">
            <span className="chip">{total} 条知识条目</span>
            <span className="chip chip-quiet">{uncertainCount} 条不确定词源</span>
            <span className="chip chip-quiet">规则合成 · 不接云端 LLM</span>
            <span className="chip chip-quiet">7 张 guidance 表</span>
          </div>
        </div>
      </header>

      <CapabilityCard
        capability={cap}
        title={t("guidance.domain_title")}
        description={t("guidance.domain_description")}
      />

      <section className="guidance-pitch-grid">
        <article>
          <p className="eyebrow">LAYER 1 · GLOBAL MAP</p>
          <h3>素材的全局地图</h3>
          <p>开场、问答、收束的结构，问题链、章节摘要与关键点，用中文先建立心理模型。</p>
        </article>
        <article>
          <p className="eyebrow">LAYER 2 · ANCHOR</p>
          <h3>当前锚点只给一条建议</h3>
          <p>你在听什么、为什么练、下一步怎么做；行内「问引导」把当前句、词或现象送入侧栏。</p>
        </article>
        <article>
          <p className="eyebrow">LAYER 3 · RESEARCH</p>
          <h3>深度研究不编造</h3>
          <p>词根词缀、词族、词源、同反义词、语域与例句，逐条附来源；词源不可靠就标 uncertain。</p>
        </article>
      </section>

      <section className="panel guidance-kb" data-testid="guidance-knowledge-base">
        <header className="guidance-kb-head">
          <div>
            <p className="eyebrow">SEEDED KNOWLEDGE · 28 ENTRIES</p>
            <h2>知识库浏览器</h2>
            <p className="panel-lede">
              词、块、语法、发音现象与篇章结构。来源覆盖 Merriam-Webster、Cambridge、Etymonline、
              BBC Learning English 与 British Council；置信度按证据强度标注。
            </p>
          </div>
          <div className="guidance-lang" role="group" aria-label="知识库语言">
            <button type="button" className={language === "zh" ? "active" : ""} onClick={() => setLanguage("zh")}>
              中文
            </button>
            <button type="button" className={language === "en" ? "active" : ""} onClick={() => setLanguage("en")}>
              EN
            </button>
          </div>
        </header>

        <div className="guidance-kb-toolbar">
          <input
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder={language === "zh" ? "搜索 term、释义或近义词…" : "Search term, definition or synonym…"}
            aria-label="搜索知识库"
          />
          <div className="guidance-kb-types" role="group" aria-label="知识类型">
            {TYPES.map((item) => (
              <button
                key={item.id}
                type="button"
                className={type === item.id ? "active" : ""}
                onClick={() => setType(item.id)}
              >
                {language === "zh" ? item.zh : item.en}
                {item.id !== "all" && byType[item.id] ? <small>{byType[item.id]}</small> : null}
              </button>
            ))}
          </div>
        </div>

        {loading ? <p className="empty-note">正在加载知识条目…</p> : null}
        {error ? <p className="empty-note">{error}</p> : null}
        {!loading && !error ? (
          <>
            <p className="guidance-kb-count">
              显示 {filtered.length} / {total} 条
            </p>
            <div className="guidance-kb-grid">
              {filtered.map((entry) => (
                <KnowledgeEntryCard key={entry.id} entry={entry} language={language} />
              ))}
            </div>
            {filtered.length === 0 ? <p className="empty-note">没有匹配的条目。</p> : null}
          </>
        ) : null}
      </section>

      <section className="guidance-boundary-grid">
        <article className="panel">
          <h3>主动提示的边界</h3>
          <p>
            反复重听、长停顿、低分、连续跳过等困惑信号才会触发；每会话最多 8 条、冷却 60 秒，
            可采纳 / 稍后 / 忽略 / 不再提示。提示只出现在侧栏，不暂停播放。
          </p>
        </article>
        <article className="panel">
          <h3>快照与审计</h3>
          <p>
            会话上下文以规范化 JSON 冻结并计算 SHA256；每条消息再附带请求时快照。事件带
            module_id=guidance、content_item_id、annotation_id、trigger、knowledge_entry_id 与 confidence。
          </p>
        </article>
        <article className="panel">
          <h3>当前不做什么</h3>
          <p>
            不调用云端 LLM、不做写作输出、不翻译整篇内容、不把不确定词源包装成事实。
            演示素材仅用于非商业本地验证。
          </p>
        </article>
      </section>
    </div>
  );
}

export const guidanceModule: ModuleDefinition = {
  id: "guidance",
  version: "0.5.0",
  kind: "support",
  status: "mvp",
  nav: { label: "引导", english: "Guidance", order: 60 },
  requires: ["listening"],
  Component: GuidancePage,
};
