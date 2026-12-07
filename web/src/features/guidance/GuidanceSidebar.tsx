import { useMemo, useRef, useState } from "react";
import { useLanguage } from "../../core/i18n";
import type {
  GuidanceConfidence,
  GuidanceHintAction,
  GuidanceKnowledgeCard,
  GuidanceLanguage,
  GuidanceMapSection,
} from "../../core/types";
import { useGuidance, type GuidanceTab } from "./GuidanceProvider";

const TABS: GuidanceTab[] = ["map", "explain", "research"];

const CONFIDENCE_LABEL: Record<GuidanceConfidence, { zh: string; en: string }> = {
  high: { zh: "高置信", en: "high" },
  medium: { zh: "中置信", en: "medium" },
  low: { zh: "低置信", en: "low" },
  uncertain: { zh: "不确定", en: "uncertain" },
};

const TYPE_LABEL: Record<string, { zh: string; en: string }> = {
  word: { zh: "单词", en: "word" },
  chunk: { zh: "语块", en: "chunk" },
  grammar: { zh: "语法", en: "grammar" },
  phenomenon: { zh: "发音现象", en: "phenomenon" },
  structure: { zh: "结构", en: "structure" },
};

const HINT_ACTION_LABEL: Record<GuidanceHintAction, { zh: string; en: string }> = {
  accept: { zh: "采纳", en: "Accept" },
  later: { zh: "稍后", en: "Later" },
  ignore: { zh: "忽略", en: "Ignore" },
  dismiss: { zh: "不再提示", en: "Don't show" },
};

function clock(ms?: number | null): string {
  if (ms === undefined || ms === null) return "—";
  const total = Math.max(0, Math.floor(ms / 1000));
  return `${String(Math.floor(total / 60)).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
}

function valueText(value: unknown): string {
  if (value === null || value === undefined || value === "") return "";
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") {
    return String(value);
  }
  return JSON.stringify(value);
}

function sectionAnchor(section: GuidanceMapSection) {
  return {
    type: "sentence" as const,
    ordinal: section.ordinal_start,
    start_ms: section.start_ms,
    end_ms: section.end_ms,
    text: section.summary,
    annotation_id: `map-section-${section.ordinal_start}`,
  };
}

function SourceList({ sources }: { sources: Record<string, unknown>[] }) {
  if (sources.length === 0) return null;
  return (
    <ul className="guidance-sources">
      {sources.map((source, index) => {
        const label = valueText(source.label ?? source.title ?? source.name);
        const url = valueText(source.url);
        return (
          <li key={`${label}-${index}`}>
            {url ? (
              <a href={url} target="_blank" rel="noreferrer noopener">
                {label || url}
              </a>
            ) : (
              label
            )}
          </li>
        );
      })}
    </ul>
  );
}

function KnowledgeCard({
  card,
  language,
  onFollowUp,
}: {
  card: GuidanceKnowledgeCard;
  language: GuidanceLanguage;
  onFollowUp: (term: string) => void;
}) {
  const { rate, lastFeedback } = useGuidance();
  const { t } = useLanguage();
  const [expanded, setExpanded] = useState(false);
  const confidence = CONFIDENCE_LABEL[card.confidence];
  const type = TYPE_LABEL[card.type] ?? { zh: card.type, en: card.type };
  const etymologyStatus = valueText(card.etymology.status);
  const rating = lastFeedback[card.id];
  const morphology = Object.entries(card.morphology).filter(([, value]) => valueText(value));

  return (
    <article className="guidance-card" data-testid="guidance-knowledge-card" data-term={card.term}>
      <header className="guidance-card-head">
        <div>
          <span className={`guidance-confidence ${card.confidence}`}>{confidence[language]}</span>
          <span className="guidance-type">{type[language]}</span>
          <h4>{card.term}</h4>
          {card.pronunciation ? <p className="guidance-pronunciation">{card.pronunciation}</p> : null}
        </div>
        <button
          type="button"
          className="guidance-link-btn"
          aria-expanded={expanded}
          onClick={() => setExpanded((current) => !current)}
        >
          {expanded ? t("guidance.less") : t("guidance.details")}
        </button>
      </header>

      <p className="guidance-definition">{card.definition}</p>

      {morphology.length > 0 ? (
        <dl className="guidance-morphology">
          {morphology.map(([key, value]) => (
            <div key={key}>
              <dt>{key}</dt>
              <dd>{valueText(value)}</dd>
            </div>
          ))}
        </dl>
      ) : null}

      {expanded ? (
        <div className="guidance-card-extra">
          {etymologyStatus ? (
            <p className={etymologyStatus === "uncertain" || etymologyStatus === "partly_uncertain" ? "guidance-caution" : ""}>
              <b>{t("guidance.etymology")}：</b>
              {valueText(card.etymology.origin) || "—"}
              {valueText(card.etymology.note) ? ` · ${valueText(card.etymology.note)}` : ""}
              {etymologyStatus === "uncertain" || etymologyStatus === "partly_uncertain"
                ? t("guidance.uncertain_note")
                : ""}
            </p>
          ) : null}
          {card.word_family.length > 0 ? (
            <p>
              <b>{t("guidance.word_family")}：</b>
              {card.word_family.join(" · ")}
            </p>
          ) : null}
          {card.synonyms.length > 0 ? (
            <p>
              <b>{t("guidance.synonyms")}：</b>
              {card.synonyms.join(", ")}
            </p>
          ) : null}
          {card.antonyms.length > 0 ? (
            <p>
              <b>{t("guidance.antonyms")}：</b>
              {card.antonyms.join(", ")}
            </p>
          ) : null}
          {valueText(card.register_culture.register) || valueText(card.register_culture.note) ? (
            <p>
              <b>{t("guidance.register")}：</b>
              {valueText(card.register_culture.register)}
              {valueText(card.register_culture.note) ? ` · ${valueText(card.register_culture.note)}` : ""}
            </p>
          ) : null}
          {card.usage_examples.length > 0 ? (
            <div className="guidance-examples">
              <b>{t("guidance.examples")}</b>
              <ul>
                {card.usage_examples.map((example, index) => (
                  <li key={index}>
                    <span lang="en">{valueText(example.text)}</span>
                    {valueText(example.translation) ? <small>{valueText(example.translation)}</small> : null}
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          <SourceList sources={card.sources} />
        </div>
      ) : null}

      <footer className="guidance-card-actions">
        <button
          type="button"
          className={rating === "useful" ? "guidance-mini active" : "guidance-mini"}
          onClick={() => void rate({ entryId: card.id }, "useful")}
        >
          {t("guidance.useful")}
        </button>
        <button
          type="button"
          className={rating === "not_useful" ? "guidance-mini active" : "guidance-mini"}
          onClick={() => void rate({ entryId: card.id }, "not_useful")}
        >
          {t("guidance.not_useful")}
        </button>
        <button type="button" className="guidance-link-btn" onClick={() => onFollowUp(card.term)}>
          {t("guidance.ask_followup")}
        </button>
      </footer>
    </article>
  );
}

export function GuidanceSidebar({ hideFabWhenClosed = false }: { hideFabWhenClosed?: boolean }) {
  const guidance = useGuidance();
  const i18n = useLanguage();
  const { t, format } = i18n;
  const {
    session,
    panel,
    messages,
    language,
    activeTab,
    setActiveTab,
    open,
    setOpen,
    loading,
    error,
    currentHint,
    hintReason,
    retry,
    explain,
    ask,
    actOnHint,
    rate,
    changeLanguage,
    setHintsEnabled,
    lastFeedback,
  } = guidance;
  const [draft, setDraft] = useState("");
  const inputRef = useRef<HTMLInputElement | null>(null);

  const rating = lastFeedback.explanation;
  const recentMessages = useMemo(() => messages.slice(-6), [messages]);

  if (!open) {
    if (hideFabWhenClosed) return null;
    return (
      <button
        type="button"
        className="guidance-fab"
        data-testid="guidance-open"
        onClick={() => setOpen(true)}
        aria-label={t("guidance.open")}
      >
        <span aria-hidden="true">◎</span>
        {t("guidance.open")}
        {currentHint ? <i className="guidance-fab-dot" aria-hidden="true" /> : null}
      </button>
    );
  }

  const submit = () => {
    if (!draft.trim()) return;
    void ask(draft);
    setDraft("");
  };

  const followUp = (term: string) => {
    setActiveTab("research");
    setDraft(format("guidance.followup", { term }));
    window.setTimeout(() => inputRef.current?.focus(), 0);
  };

  const chooseLanguage = (next: GuidanceLanguage) => {
    void changeLanguage(next);
    void i18n.switchLanguage("explanation", next).catch(() => undefined);
  };

  return (
    <>
      <button
        type="button"
        className="guidance-backdrop"
        aria-label={t("guidance.close")}
        onClick={() => setOpen(false)}
      />
      <aside className="guidance-rail" data-testid="guidance-sidebar" aria-label={t("guidance.title")}>
        <header className="guidance-head">
          <div>
            <p className="eyebrow">GUIDANCE · RULES v1</p>
            <h3>{t("guidance.heading")}</h3>
          </div>
          <div className="guidance-head-actions">
            <div className="guidance-lang" role="group" aria-label={t("language.explanation")}>
              <button
                type="button"
                className={language === "zh" ? "active" : ""}
                onClick={() => chooseLanguage("zh")}
              >
                中
              </button>
              <button
                type="button"
                className={language === "en" ? "active" : ""}
                onClick={() => chooseLanguage("en")}
              >
                EN
              </button>
            </div>
            <button
              type="button"
              className="guidance-close"
              onClick={() => setOpen(false)}
              aria-label={t("guidance.close")}
            >
              ×
            </button>
          </div>
        </header>

        {currentHint ? (
          <section className="guidance-hint" data-testid="guidance-hint" aria-live="polite">
            <p className="guidance-hint-label">
              {t("guidance.hint_label")}
            </p>
            <p>{currentHint.prompt}</p>
            <div className="guidance-hint-actions">
              {(Object.keys(HINT_ACTION_LABEL) as GuidanceHintAction[]).map((action) => (
                <button
                  key={action}
                  type="button"
                  className={action === "accept" ? "guidance-btn small" : "guidance-mini"}
                  onClick={() => void actOnHint(action)}
                >
                  {HINT_ACTION_LABEL[action][language]}
                </button>
              ))}
            </div>
          </section>
        ) : null}

        {error ? (
          <div className="guidance-error" role="alert">
            <p>{error}</p>
            <button type="button" className="guidance-btn small" onClick={retry}>
              {t("action.retry")}
            </button>
          </div>
        ) : null}

        {loading && !panel ? (
          <div className="guidance-loading">
            <span className="guidance-spinner" />
            {t("guidance.loading")}
          </div>
        ) : null}

        {panel ? (
          <>
            <nav className="guidance-tabs" role="tablist" aria-label={t("guidance.tab_aria")}>
              {TABS.map((tab) => (
                <button
                  key={tab}
                  type="button"
                  role="tab"
                  aria-selected={activeTab === tab}
                  className={activeTab === tab ? "active" : ""}
                  onClick={() => setActiveTab(tab)}
                >
                  {t(`guidance.${tab}`)}
                </button>
              ))}
            </nav>

            <div className="guidance-body">
              {activeTab === "map" ? (
                <section className="guidance-map" data-testid="guidance-tab-map">
                  <h4>{panel.global_map.title}</h4>
                  <p className="guidance-overview">{panel.global_map.overview}</p>
                  <div className="guidance-map-meta">
                    <span>{format("guidance.sentence_count", { count: panel.global_map.sentence_count })}</span>
                    <span>{clock(panel.global_map.duration_ms)}</span>
                    <span>{format("guidance.question_count", { count: panel.global_map.questions.length })}</span>
                  </div>
                  {panel.global_map.questions.length > 0 ? (
                    <div className="guidance-questions">
                      <b>{t("guidance.questions")}</b>
                      <ol>
                        {panel.global_map.questions.map((question, index) => (
                          <li key={index}>{question}</li>
                        ))}
                      </ol>
                    </div>
                  ) : null}
                  <ol className="guidance-sections">
                    {panel.global_map.sections.map((section) => (
                      <li key={`${section.label}-${section.ordinal_start}`}>
                        <button
                          type="button"
                          className="guidance-section"
                          onClick={() => void explain(sectionAnchor(section))}
                          title={t("guidance.explain")}
                        >
                          <span className={`guidance-section-kind ${section.kind}`}>{section.label}</span>
                          <span className="guidance-section-range">
                            {format("guidance.section_range", {
                              start: section.ordinal_start,
                              end: section.ordinal_end,
                              time: clock(section.start_ms),
                            })}
                          </span>
                          <span className="guidance-section-summary">{section.summary}</span>
                          {section.key_points.length > 0 ? (
                            <span className="guidance-section-points">{section.key_points.join(" · ")}</span>
                          ) : null}
                        </button>
                      </li>
                    ))}
                  </ol>
                </section>
              ) : null}

              {activeTab === "explain" ? (
                <section className="guidance-explain" data-testid="guidance-tab-explain">
                  <div className="guidance-anchor-line">
                    <span className={`guidance-anchor-type ${panel.explanation.anchor_type}`}>
                      {panel.explanation.anchor_type}
                    </span>
                    <span className="guidance-anchor-text">{panel.explanation.text}</span>
                    {panel.explanation.sentence_ordinal !== null ? (
                      <span className="guidance-anchor-ordinal">
                        {format("guidance.ordinal", { ordinal: panel.explanation.sentence_ordinal })}
                        {panel.explanation.start_ms !== null ? ` · ${clock(panel.explanation.start_ms)}` : ""}
                      </span>
                    ) : null}
                  </div>

                  <div className="guidance-layer-card">
                    <p className="guidance-layer-label">{t("guidance.what")}</p>
                    <p>{panel.explanation.what}</p>
                  </div>
                  <div className="guidance-layer-card">
                    <p className="guidance-layer-label">{t("guidance.why")}</p>
                    <p>{panel.explanation.why}</p>
                  </div>
                  <div className="guidance-layer-card action">
                    <p className="guidance-layer-label">{t("guidance.action")}</p>
                    <p>{panel.explanation.action}</p>
                  </div>

                  <div className="guidance-feedback-row">
                    <span>{t("guidance.feedback_question")}</span>
                    <button
                      type="button"
                      className={rating === "useful" ? "guidance-mini active" : "guidance-mini"}
                      onClick={() => void rate({}, "useful")}
                    >
                      {t("guidance.useful")}
                    </button>
                    <button
                      type="button"
                      className={rating === "not_useful" ? "guidance-mini active" : "guidance-mini"}
                      onClick={() => void rate({}, "not_useful")}
                    >
                      {t("guidance.not_useful")}
                    </button>
                  </div>

                  {panel.research.length > 0 ? (
                    <p className="guidance-inline-note">
                      {format("guidance.research_linked", { count: panel.research.length })}
                    </p>
                  ) : null}

                  {recentMessages.length > 0 ? (
                    <div className="guidance-thread" data-testid="guidance-thread">
                      <p className="guidance-thread-label">{t("guidance.thread")}</p>
                      {recentMessages.map((message) => (
                        <div key={message.id} className={`guidance-message ${message.role}`}>
                          <span>
                            {message.role === "user"
                              ? t("guidance.message_you")
                              : t("guidance.message_guide")}
                          </span>
                          <p>{message.content}</p>
                        </div>
                      ))}
                    </div>
                  ) : null}
                </section>
              ) : null}

              {activeTab === "research" ? (
                <section className="guidance-research" data-testid="guidance-tab-research">
                  {panel.research.length === 0 ? (
                    <p className="guidance-empty">
                      {t("guidance.empty_research")}
                    </p>
                  ) : (
                    panel.research.map((card) => (
                      <KnowledgeCard key={card.id} card={card} language={language} onFollowUp={followUp} />
                    ))
                  )}
                </section>
              ) : null}
            </div>

            <div className="guidance-ask">
              <label htmlFor="guidance-question" className="sr-only">
                {t("guidance.ask_label")}
              </label>
              <input
                id="guidance-question"
                ref={inputRef}
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey) {
                    event.preventDefault();
                    submit();
                  }
                }}
                placeholder={t("guidance.ask_placeholder")}
                maxLength={1000}
              />
              <button type="button" className="guidance-btn" onClick={submit} disabled={!draft.trim()}>
                {t("guidance.ask_button")}
              </button>
            </div>

            <footer className="guidance-foot">
              {session ? (
                <label className="guidance-toggle">
                  <input
                    type="checkbox"
                    checked={session.hints_enabled}
                    onChange={(event) => void setHintsEnabled(event.target.checked)}
                  />
                  {t("guidance.hints_toggle")}
                </label>
              ) : null}
              <span>
                {panel.context.module_id ? String(panel.context.module_id) : ""} ·{" "}
                {t("guidance.foot_snapshot")} {session?.context_hash.slice(0, 8) ?? "—"}
              </span>
              {hintReason === "disabled" ? (
                <span className="guidance-foot-note">{t("guidance.foot_hint_off")}</span>
              ) : null}
            </footer>
          </>
        ) : null}

        {!panel && !loading && !error ? (
          <p className="guidance-empty">
            {t("guidance.empty")}
          </p>
        ) : null}
      </aside>
    </>
  );
}
