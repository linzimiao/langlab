import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { CapabilityCard } from "../../core/CapabilityCard";
import { anonymousId } from "../../core/anonymous";
import { api } from "../../core/api";
import { useLanguage } from "../../core/i18n";
import { uuid } from "../../core/lib";
import type {
  Capability,
  WritingDifficulty,
  WritingFeedback,
  WritingGenre,
  WritingLearnedItem,
  WritingMetrics,
  WritingPanel,
  WritingPrompt,
  WritingRevision,
  WritingSourceModule,
} from "../../core/types";
import { useGuidance } from "../guidance/GuidanceProvider";
import { OnboardingCard } from "../onboarding/OnboardingCard";
import { useOnboarding } from "../onboarding/useOnboarding";
import { requestSourceJump } from "./sourceJump";

interface Props {
  capability?: Capability;
}

interface GeneratorState {
  genre: WritingGenre;
  difficulty: WritingDifficulty;
  goal: string;
  interests: string;
}

const SESSION_KEY = "langlab.writing.session";

const GENRE_LABEL: Record<string, string> = {
  personal_narrative: "个人叙事",
  work: "工作场景",
  story: "故事",
  diary: "日记",
  topic_response: "话题回应",
  retell: "复述写作",
};

const DIFFICULTY_LABEL: Record<string, string> = {
  word: "词组级",
  short: "短句级",
  paragraph: "段落级",
  full: "全文级",
};

const ITEM_TYPE_LABEL: Record<string, string> = {
  word: "单词",
  chunk: "语块",
  sentence: "句子",
};

const MODULE_LABEL: Record<WritingSourceModule, string> = {
  listening: "听力",
  reading: "阅读",
  speaking: "口语",
};

const MODULE_ORDER: WritingSourceModule[] = ["listening", "reading", "speaking"];

const GENERATOR_DEFAULT: GeneratorState = {
  genre: "work",
  difficulty: "paragraph",
  goal: "能用英文说明一个问题、影响和下一步",
  interests: "销售, 职业成长",
};

function percent(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return `${Math.round(value * 100)}%`;
}

function decimal(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined) return "—";
  return value.toFixed(digits);
}

function countText(text: string): { words: number; native: number } {
  const words = (text.match(/[A-Za-z]+(?:['’\-][A-Za-z]+)*/g) ?? []).length;
  const native = (text.match(/[\u3400-\u4dbf\u4e00-\u9fff]/g) ?? []).length;
  return { words, native };
}

function shortDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return `${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")} ${String(
    date.getHours(),
  ).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`;
}

function Sparkline({ values, color }: { values: number[]; color: string }) {
  if (values.length < 2) return null;
  const width = 150;
  const height = 34;
  const max = Math.max(...values, 0.01);
  const points = values
    .map((value, index) => {
      const x = (index / (values.length - 1)) * width;
      const y = height - 4 - (value / max) * (height - 8);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
  return (
    <svg className="writing-spark" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="趋势折线">
      <polyline points={points} fill="none" stroke={color} strokeWidth="2.4" strokeLinecap="round" />
    </svg>
  );
}

function MetricGrid({ metrics }: { metrics: WritingMetrics }) {
  const cards = [
    { label: "母语占比", value: percent(metrics.native_ratio), hint: `${metrics.cjk_chars ?? 0} 个 CJK 字符` },
    { label: "TTR", value: decimal(metrics.ttr, 3), hint: `不同词 / ${metrics.word_count ?? 0} 词` },
    { label: "MSTTR", value: decimal(metrics.msttr, 3), hint: "50 词窗口平均" },
    { label: "平均句长", value: decimal(metrics.avg_sentence_length, 1), hint: `${metrics.sentence_count ?? 0} 句` },
    { label: "目标覆盖", value: percent(metrics.target_coverage), hint: `${metrics.target_matched?.length ?? 0}/${metrics.target_total ?? 0}` },
    { label: "从句标记", value: String(metrics.clause_markers ?? 0), hint: `每句 ${decimal(metrics.clause_markers_per_sentence, 2)}` },
  ];
  return (
    <div className="writing-metric-grid">
      {cards.map((card) => (
        <div key={card.label} className="writing-metric-card">
          <span>{card.label}</span>
          <b>{card.value}</b>
          <small>{card.hint}</small>
        </div>
      ))}
    </div>
  );
}

function MetricsPanel({ metrics }: { metrics: WritingMetrics }) {
  const warnings = (metrics.checks ?? []).filter((check) => check.severity === "warn");
  return (
    <section className="panel writing-metrics" data-testid="writing-metrics">
      <header className="panel-head">
        <div>
          <p className="eyebrow">RULE METRICS</p>
          <h3>可解释写作指标</h3>
        </div>
        <span className="chip chip-quiet">{metrics.metric_version ?? "尚未评估"}</span>
      </header>
      {metrics.metric_version ? (
        <>
          <MetricGrid metrics={metrics} />
          {warnings.length > 0 ? (
            <ul className="writing-checks">
              {warnings.map((check) => (
                <li key={check.code}>
                  <b>{check.code}</b>
                  <span>{check.detail}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="writing-ok-note">基础检查未触发明显警告；这只说明指标稳定，不代表语法正确。</p>
          )}
          {(metrics.repeated ?? []).length > 0 || (metrics.spelling ?? []).length > 0 ? (
            <div className="writing-detail-lists">
              {(metrics.repeated ?? []).length > 0 ? (
                <div>
                  <b>重复内容词</b>
                  <p>
                    {(metrics.repeated ?? [])
                      .map((item) => `${item.word}×${item.count}${item.synonyms.length ? `（可试：${item.synonyms.join("/")}）` : ""}`)
                      .join(" · ")}
                  </p>
                </div>
              ) : null}
              {(metrics.spelling ?? []).length > 0 ? (
                <div>
                  <b>基础拼写</b>
                  <p>{(metrics.spelling ?? []).map((item) => `${item.word} → ${item.suggestion}`).join(" · ")}</p>
                </div>
              ) : null}
            </div>
          ) : null}
          <details className="writing-explanations">
            <summary>公式与口径（{metrics.explanations?.length ?? 0} 项）</summary>
            <ul>
              {(metrics.explanations ?? []).map((item) => (
                <li key={item.metric}>
                  <b>{item.label}</b>
                  <code>{item.formula}</code>
                  <span>{item.note}</span>
                </li>
              ))}
            </ul>
          </details>
        </>
      ) : (
        <p className="empty-note">保存草稿后会出现规则指标；点击「评估」才会生成反馈与历史趋势。</p>
      )}
    </section>
  );
}

function FeedbackCard({
  feedback,
  busy,
  onAction,
}: {
  feedback: WritingFeedback;
  busy: boolean;
  onAction: (action: "accept" | "dismiss") => void;
}) {
  return (
    <article className={`writing-feedback-card ${feedback.status}`} data-code={feedback.code}>
      <header>
        <span className={`writing-severity ${feedback.severity}`}>{feedback.severity === "warn" ? "建议" : "提示"}</span>
        <code>{feedback.code}</code>
        <span className="writing-feedback-status">
          {feedback.status === "accepted" ? "已采纳" : feedback.status === "dismissed" ? "已忽略" : "待处理"}
        </span>
      </header>
      <p className="writing-feedback-message">{feedback.message}</p>
      <p className="writing-feedback-suggestion">{feedback.suggestion}</p>
      <footer>
        {feedback.status === "active" ? (
          <>
            <button type="button" className="btn btn-small btn-primary" disabled={busy} onClick={() => onAction("accept")}>
              采纳
            </button>
            <button type="button" className="btn btn-small btn-ghost" disabled={busy} onClick={() => onAction("dismiss")}>
              忽略
            </button>
          </>
        ) : null}
        {feedback.metric ? <small>metric · {feedback.metric}</small> : null}
      </footer>
    </article>
  );
}

function RevisionCompare({
  revision,
  previous,
  onLoad,
}: {
  revision: WritingRevision;
  previous: WritingRevision | null;
  onLoad: (revision: WritingRevision) => void;
}) {
  const diff = revision.diff ?? {};
  return (
    <div className="writing-compare" data-testid="writing-revision-compare">
      <header>
        <div>
          <b>版本 {revision.version}</b>
          <small>
            {revision.word_count} 词 · 变化率 {percent(diff.change_ratio)} · 新增 {diff.added_words ?? 0} / 删除{" "}
            {diff.removed_words ?? 0}
          </small>
        </div>
        <button type="button" className="btn btn-small btn-ghost" onClick={() => onLoad(revision)}>
          载入编辑
        </button>
      </header>
      <div className="writing-diff-tokens">
        {(diff.added ?? []).slice(0, 12).map((word, index) => (
          <span key={`added-${word}-${index}`} className="added">
            +{word}
          </span>
        ))}
        {(diff.removed ?? []).slice(0, 12).map((word, index) => (
          <span key={`removed-${word}-${index}`} className="removed">
            −{word}
          </span>
        ))}
        {(diff.added ?? []).length === 0 && (diff.removed ?? []).length === 0 ? (
          <span className="chip chip-quiet">没有词级增删</span>
        ) : null}
      </div>
      <div className="writing-compare-columns">
        <div>
          <b>上一版本</b>
          <pre>{previous?.content || "（初稿）"}</pre>
        </div>
        <div>
          <b>当前选中</b>
          <pre>{revision.content}</pre>
        </div>
      </div>
    </div>
  );
}

export function WritingPage({ capability }: Props) {
  const guidance = useGuidance();
  const { t, contentLanguage } = useLanguage();
  const anon = useMemo(() => anonymousId(), []);
  const [prompts, setPrompts] = useState<WritingPrompt[]>([]);
  const [selectedPromptId, setSelectedPromptId] = useState<string | null>(null);
  const onboarding = useOnboarding("writing", selectedPromptId);
  const [panel, setPanel] = useState<WritingPanel | null>(null);
  const [content, setContent] = useState("");
  const [items, setItems] = useState<WritingLearnedItem[]>([]);
  const [itemTotal, setItemTotal] = useState(0);
  const [moduleFilter, setModuleFilter] = useState<WritingSourceModule | "all">("all");
  const [itemQuery, setItemQuery] = useState("");
  const [generator, setGenerator] = useState<GeneratorState>(GENERATOR_DEFAULT);
  const [selectedRevisionId, setSelectedRevisionId] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const editorRef = useRef<HTMLTextAreaElement | null>(null);

  useEffect(() => {
    if (window.matchMedia("(max-width: 1180px)").matches) guidance.setOpen(false);
  }, [guidance.setOpen]);

  useEffect(() => {
    let cancelled = false;
    api
      .writingPrompts({ limit: 100, language: contentLanguage })
      .then((list) => {
        if (cancelled) return;
        setPrompts(list);
        setSelectedPromptId((current) => {
          if (current && list.some((prompt) => prompt.id === current)) return current;
          return (list.find((prompt) => prompt.difficulty) ?? list[0])?.id ?? null;
        });
      })
      .catch((cause: unknown) => {
        if (!cancelled) setError(cause instanceof Error ? cause.message : "加载写作任务失败");
      });
    return () => {
      cancelled = true;
    };
  }, [contentLanguage]);

  useEffect(() => {
    let cancelled = false;
    const stored = window.localStorage.getItem(SESSION_KEY);
    if (!stored) return;
    api
      .writingSession(stored)
      .then((restored) => {
        if (cancelled) return;
        setPanel(restored);
        setContent(restored.draft.content);
        setSelectedPromptId(restored.prompt.id);
        setSelectedRevisionId(restored.latest_revision?.id ?? null);
      })
      .catch(() => {
        window.localStorage.removeItem(SESSION_KEY);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    const timer = window.setTimeout(() => {
      api
        .writingItems({ module: moduleFilter, q: itemQuery.trim() || undefined, limit: 120 })
        .then((payload) => {
          if (cancelled) return;
          setItems(payload.items);
          setItemTotal(payload.total);
        })
        .catch((cause: unknown) => {
          if (!cancelled) setError(cause instanceof Error ? cause.message : "加载已学内容失败");
        });
    }, 220);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [itemQuery, moduleFilter]);

  const selectedPrompt = useMemo(
    () => prompts.find((prompt) => prompt.id === selectedPromptId) ?? panel?.prompt ?? null,
    [panel?.prompt, prompts, selectedPromptId],
  );
  const metrics = panel?.draft.metrics ?? {};
  const revisions = panel?.revisions ?? [];
  const selectedRevision = revisions.find((revision) => revision.id === selectedRevisionId) ?? revisions[0] ?? null;
  const previousRevision = selectedRevision
    ? revisions[revisions.findIndex((revision) => revision.id === selectedRevision.id) + 1] ?? null
    : null;
  const usage = panel?.usage;
  const counts = countText(content);
  const wordRange = selectedPrompt?.rubric.word_range;
  const rangeText = Array.isArray(wordRange) && wordRange.length === 2 ? `${wordRange[0]}–${wordRange[1]} 词` : "按任务要求";

  const refreshSession = useCallback(async (sessionId: string) => {
    const next = await api.writingSession(sessionId);
    setPanel(next);
    setContent(next.draft.content);
    setSelectedPromptId(next.prompt.id);
    setSelectedRevisionId(next.latest_revision?.id ?? null);
    return next;
  }, []);

  const startTask = useCallback(
    async (promptId: string) => {
      if (panel?.prompt.id === promptId) {
        setNotice("这个任务已经在进行中，继续写即可。");
        return;
      }
      setBusy("start");
      setError(null);
      try {
        const next = await api.writingCreateSession({
          prompt_id: promptId,
          anonymous_id: anon,
          client_session_id: `writing-${promptId}-${uuid()}`,
        });
        setPanel(next);
        setContent(next.draft.content);
        setSelectedPromptId(promptId);
        setSelectedRevisionId(next.latest_revision?.id ?? null);
        window.localStorage.setItem(SESSION_KEY, next.session.id);
        setNotice("任务已开始。先插入一个已学表达，再写第一版并保存。");
      } catch (cause) {
        setError(cause instanceof Error ? cause.message : "创建写作会话失败");
      } finally {
        setBusy(null);
      }
    },
    [anon, panel?.prompt.id],
  );

  const generateTask = async () => {
    setBusy("generate");
    setError(null);
    try {
      const interests = generator.interests
        .split(/[,，、]/)
        .map((value) => value.trim())
        .filter(Boolean);
      const generated = await api.writingGeneratePrompt({
        genre: generator.genre,
        difficulty: generator.difficulty,
        goal: generator.goal.trim() || null,
        interests,
      });
      setPrompts((current) => [generated, ...current.filter((prompt) => prompt.id !== generated.id)]);
      setSelectedPromptId(generated.id);
      setSelectedRevisionId(null);
      await startTask(generated.id);
      setNotice(`已生成「${generated.title}」，并开始了新任务。`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "生成写作任务失败");
    } finally {
      setBusy(null);
    }
  };

  const insertItem = async (item: WritingLearnedItem) => {
    if (!panel) {
      setNotice("请先点击「开始这个任务」，再插入已学表达。");
      return;
    }
    setContent((current) => {
      const base = current.replace(/\s+$/, "");
      return `${base}${base ? " " : ""}${item.text}`;
    });
    window.setTimeout(() => {
      const editor = editorRef.current;
      if (editor) {
        editor.focus();
        editor.setSelectionRange(editor.value.length, editor.value.length);
      }
    }, 0);
    try {
      const result = await api.writingRecordItem(panel.session.id, {
        source_module: item.source_module,
        content_item_id: item.content_item_id,
        anchor_id: item.anchor_id,
        item_type: item.item_type,
        text: item.text,
        normalized: item.normalized,
        metadata: { source_title: item.source_title, ordinal: item.ordinal },
      });
      setPanel((current) => (current ? { ...current, usage: result.summary } : current));
      setNotice(`已插入「${item.text}」并记录复用。`);
    } catch (cause) {
      setNotice(cause instanceof Error ? cause.message : "插入成功，但复用记录保存失败");
    }
  };

  const jumpToSource = (item: WritingLearnedItem) => {
    requestSourceJump({
      source_module: item.source_module,
      content_item_id: item.content_item_id,
      anchor_id: item.anchor_id,
      start_ms: item.start_ms,
      end_ms: item.end_ms,
      text: item.text,
      item_type: item.item_type,
      sentence_id: item.anchor.sentence_id ?? null,
      target_unit_id: item.anchor.target_unit_id ?? null,
    });
    if (panel) {
      void api
        .writingEvents(
          panel.session.id,
          [
            {
              event_type: "source_jump",
              content_item_id: item.content_item_id,
              annotation_id: item.anchor_id,
              metric_version: metrics.metric_version ?? null,
              payload: {
                target: item.source_module,
                text: item.text,
                item_type: item.item_type,
              },
            },
          ],
          anon,
        )
        .catch(() => undefined);
    }
    setNotice(`正在跳转到${MODULE_LABEL[item.source_module]}的原始锚点…`);
    window.location.hash = `/${item.source_module}`;
  };

  const researchItem = (item: WritingLearnedItem) => {
    guidance.configure({
      moduleId: item.source_module,
      contentItemId: item.content_item_id,
      anchor: {
        type: item.item_type,
        id: item.anchor_id,
        text: item.text,
        sentence_id: item.anchor.sentence_id ?? null,
        ordinal: item.ordinal,
        start_ms: item.start_ms,
        end_ms: item.end_ms,
        annotation_id: item.anchor_id,
      },
    });
    guidance.setActiveTab("research");
    guidance.setOpen(true);
    setNotice(`已把「${item.text}」送入引导侧栏，查看词源/语块/来源卡片。`);
  };

  const saveDraft = async () => {
    if (!panel) return;
    setBusy("save");
    setError(null);
    try {
      const result = await api.writingSaveDraft(panel.session.id, content);
      const next = await refreshSession(panel.session.id);
      setNotice(
        result.revision
          ? `已保存版本 ${result.revision.version}，新增 ${result.revision.diff.added_words ?? 0} 词、删除 ${result.revision.diff.removed_words ?? 0} 词。`
          : "内容没有变化，未新增版本。",
      );
      if (next.revisions[0]) setSelectedRevisionId(next.revisions[0].id);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "保存草稿失败");
    } finally {
      setBusy(null);
    }
  };

  const evaluateDraft = async () => {
    if (!panel) return;
    if (!content.trim()) {
      setNotice("草稿为空，先写一点内容再评估。");
      return;
    }
    setBusy("evaluate");
    setError(null);
    try {
      await api.writingSaveDraft(panel.session.id, content);
      const result = await api.writingEvaluate(panel.session.id);
      const next = await refreshSession(panel.session.id);
      if (next.revisions[0]) setSelectedRevisionId(next.revisions[0].id);
      setNotice(
        `评估完成 · 目标覆盖 ${percent(result.attempt.target_coverage)} · ${result.feedback.length} 条建议。规则指标不判断语法正确性。`,
      );
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "评估失败");
    } finally {
      setBusy(null);
    }
  };

  const actOnFeedback = async (feedback: WritingFeedback, action: "accept" | "dismiss") => {
    if (!panel) return;
    setBusy(`feedback-${feedback.id}`);
    try {
      await api.writingPatchFeedback(feedback.id, action);
      await refreshSession(panel.session.id);
      setNotice(action === "accept" ? "已采纳建议；下一版可以对照修改。" : "已忽略这条建议。");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "反馈操作失败");
    } finally {
      setBusy(null);
    }
  };

  const finishSession = async () => {
    if (!panel) return;
    setBusy("finish");
    try {
      await api.writingPatchSession(panel.session.id, { status: "completed" });
      await refreshSession(panel.session.id);
      setNotice("本次写作已标记完成；历史版本和指标仍会保留。");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "结束会话失败");
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="domain-page study-page writing-studio">
      <header className="page-hero study-hero">
        <div className="hero-copy">
          <p className="eyebrow">WRITING · RULES v1</p>
          <h1>{t("page.writing.title")}</h1>
          <p className="hero-summary">
            {t("page.writing.subtitle")} {t("page.writing.summary")}
          </p>
          <div className="hero-meta">
            <span className="chip">5 体裁 × 4 难度</span>
            <span className="chip chip-quiet">版本化草稿与差异</span>
            <span className="chip chip-quiet">规则指标 writing-metrics-1.0</span>
          </div>
        </div>
      </header>

      <OnboardingCard moduleId="writing" controller={onboarding} />

      <details className="study-meta-drawer study-contract-drawer" data-testid="writing-contract">
        <summary>
          <span className="eyebrow">DOMAIN CONTRACT · 模块边界</span>
          <span>能力清单、成熟度与数据表</span>
        </summary>
        <CapabilityCard
          capability={capability}
          title={t("writing.domain_title")}
          description={t("writing.domain_description")}
        />
      </details>

      {error ? (
        <div className="writing-alert error" role="alert">
          {error}
        </div>
      ) : null}
      {notice ? (
        <div className="writing-alert info" role="status">
          {notice}
        </div>
      ) : null}

      <div className="writing-layout">
        <div className="writing-column">
          <section className="panel writing-task-card study-sticky-panel" data-testid="writing-task-card">
            <header className="panel-head">
              <div>
                <p className="eyebrow">WRITING TASK</p>
                <h3>{selectedPrompt?.title ?? "选择一个写作任务"}</h3>
              </div>
              <select
                className="segment-select"
                aria-label="选择写作任务"
                value={selectedPromptId ?? ""}
                onChange={(event) => {
                  setSelectedPromptId(event.target.value);
                  setSelectedRevisionId(null);
                  const prompt = prompts.find((item) => item.id === event.target.value);
                  if (panel && prompt && panel.prompt.id !== prompt.id) {
                    setNotice("已切换任务卡；点击「开始这个任务」创建新的写作会话。");
                  }
                }}
              >
                {prompts.map((prompt) => (
                  <option key={prompt.id} value={prompt.id}>
                    {prompt.title}
                  </option>
                ))}
              </select>
            </header>

            <div className="writing-meta-row">
              <span className="chip">{GENRE_LABEL[selectedPrompt?.genre ?? ""] ?? selectedPrompt?.genre ?? "体裁"}</span>
              <span className="chip chip-quiet">
                {DIFFICULTY_LABEL[selectedPrompt?.difficulty ?? ""] ?? "自选难度"}
              </span>
              <span className="chip chip-quiet">{selectedPrompt?.level ?? "B1"}</span>
              <span className="chip chip-quiet">{rangeText}</span>
              <span className="chip chip-quiet">{selectedPrompt?.target_items.length ?? 0} 个目标表达</span>
            </div>

            {selectedPrompt ? (
              <>
                <pre className="writing-brief">{selectedPrompt.instructions_zh ?? selectedPrompt.prompt}</pre>
                {selectedPrompt.target_items.length > 0 ? (
                  <div className="writing-targets" data-testid="writing-targets">
                    {selectedPrompt.target_items.map((target) => (
                      <span key={`${target.source_module}-${target.text}`} className="writing-target-chip">
                        <b>{target.text}</b>
                        <small>{target.source_module ? MODULE_LABEL[target.source_module] : "任务目标"}</small>
                      </span>
                    ))}
                  </div>
                ) : null}
              </>
            ) : (
              <p className="empty-note">暂无可用的写作任务，使用下面的规则生成器创建一个。</p>
            )}

            <div className="writing-generate" data-testid="writing-generator">
              <div className="writing-generate-head">
                <div>
                  <p className="eyebrow">RULE GENERATOR</p>
                  <b>按目标、兴趣与已学内容生成任务</b>
                </div>
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={busy === "generate"}
                  onClick={() => void generateTask()}
                >
                  {busy === "generate" ? "生成中…" : "生成新任务"}
                </button>
              </div>
              <div className="writing-generate-grid">
                <label>
                  <span>体裁</span>
                  <select
                    value={generator.genre}
                    onChange={(event) => setGenerator({ ...generator, genre: event.target.value as WritingGenre })}
                  >
                    <option value="personal_narrative">个人叙事</option>
                    <option value="work">工作场景</option>
                    <option value="story">故事</option>
                    <option value="diary">日记</option>
                    <option value="topic_response">话题回应</option>
                  </select>
                </label>
                <label>
                  <span>难度</span>
                  <select
                    value={generator.difficulty}
                    onChange={(event) =>
                      setGenerator({ ...generator, difficulty: event.target.value as WritingDifficulty })
                    }
                  >
                    <option value="word">词组级</option>
                    <option value="short">短句级</option>
                    <option value="paragraph">段落级</option>
                    <option value="full">全文级</option>
                  </select>
                </label>
                <label className="wide">
                  <span>学习目标</span>
                  <input
                    value={generator.goal}
                    maxLength={200}
                    onChange={(event) => setGenerator({ ...generator, goal: event.target.value })}
                  />
                </label>
                <label>
                  <span>兴趣（逗号分隔）</span>
                  <input
                    value={generator.interests}
                    onChange={(event) => setGenerator({ ...generator, interests: event.target.value })}
                  />
                </label>
              </div>
            </div>

            <div className="writing-start-row">
              {panel && selectedPrompt && panel.prompt.id === selectedPrompt.id ? (
                <>
                  <span className="writing-session-state">
                    会话进行中 · 草稿 v{panel.draft.version} · {panel.session.status === "completed" ? "已完成" : "可继续编辑"}
                  </span>
                  {panel.session.status === "active" ? (
                    <button type="button" className="btn btn-small btn-ghost" disabled={busy === "finish"} onClick={() => void finishSession()}>
                      标记完成
                    </button>
                  ) : null}
                </>
              ) : (
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={!selectedPrompt || busy === "start"}
                  onClick={() => selectedPrompt && void startTask(selectedPrompt.id)}
                >
                  {busy === "start" ? "正在创建…" : t("writing.start")}
                </button>
              )}
              <span className="panel-footnote">任务说明中文，输出英文；允许先写中文关键词再逐步替换。</span>
            </div>
          </section>

          <section className="panel writing-items" data-testid="writing-learned-items">
            <header className="panel-head">
              <div>
                <p className="eyebrow">LEARNED CONTENT</p>
                <h3>已学内容工作台</h3>
              </div>
              <span className="chip chip-quiet">{itemTotal} 条</span>
            </header>
            <div className="writing-item-controls">
              <div className="writing-module-tabs" role="tablist" aria-label="来源筛选">
                {(["all", ...MODULE_ORDER] as const).map((module) => (
                  <button
                    key={module}
                    type="button"
                    role="tab"
                    aria-selected={moduleFilter === module}
                    className={moduleFilter === module ? "active" : ""}
                    onClick={() => setModuleFilter(module)}
                  >
                    {module === "all" ? "全部" : MODULE_LABEL[module]}
                  </button>
                ))}
              </div>
              <input
                className="writing-item-search"
                value={itemQuery}
                placeholder="搜索词、语块或句子…"
                aria-label="搜索已学内容"
                onChange={(event) => setItemQuery(event.target.value)}
              />
            </div>
            <div className="writing-item-list">
              {items.map((item) => (
                <article
                  key={`${item.source_module}-${item.anchor_id}-${item.normalized}`}
                  className="writing-item"
                  data-testid="writing-learned-item"
                  data-module={item.source_module}
                  data-text={item.text}
                >
                  <header>
                    <span className={`writing-item-type ${item.item_type}`}>{ITEM_TYPE_LABEL[item.item_type]}</span>
                    <b>{item.text}</b>
                    <span className="writing-item-source">
                      {MODULE_LABEL[item.source_module]} · {item.source_title ?? "已学素材"}
                    </span>
                  </header>
                  {item.example && item.example !== item.text ? <p className="writing-item-example">{item.example}</p> : null}
                  <footer>
                    <button type="button" className="btn btn-small btn-primary" disabled={!panel} onClick={() => void insertItem(item)}>
                       {t("writing.insert")}
                    </button>
                    <button type="button" className="btn btn-small btn-ghost" onClick={() => jumpToSource(item)}>
                       {t("writing.source_jump")}
                    </button>
                    <button type="button" className="btn btn-small btn-ghost" onClick={() => researchItem(item)}>
                       {t("writing.research")}
                    </button>
                  </footer>
                </article>
              ))}
              {items.length === 0 ? <p className="empty-note">没有匹配的已学内容。</p> : null}
            </div>
            <p className="panel-footnote">
              插入会把表达追加到草稿末尾并记录来源；「回看锚点」跳到听力/阅读/口语的原始位置，「深度研究」打开引导侧栏。
            </p>
          </section>
        </div>

        <div className="writing-column">
          <section className="panel writing-editor-panel" data-testid="writing-editor">
            <header className="panel-head">
              <div>
                <p className="eyebrow">DRAFT</p>
                <h3>草稿编辑器</h3>
              </div>
              <div className="writing-editor-actions">
                <button
                  type="button"
                  className="btn btn-small btn-ghost"
                  disabled={!panel || busy === "save"}
                  onClick={() => void saveDraft()}
                >
                  {busy === "save" ? "保存中…" : t("writing.save")}
                </button>
                <button
                  type="button"
                  className="btn btn-small btn-primary"
                  disabled={!panel || busy === "evaluate"}
                  onClick={() => void evaluateDraft()}
                >
                  {busy === "evaluate" ? "评估中…" : t("writing.evaluate")}
                </button>
              </div>
            </header>
            <textarea
              ref={editorRef}
              className="writing-textarea"
              value={content}
              rows={14}
              lang="en"
              disabled={!panel}
              placeholder={
                panel
                  ? "Write in English. 不会的词可以先写中文，再逐步替换；保存后会显示可解释指标。"
                  : "先在上方点击「开始这个任务」，再开始写作。"
              }
              onChange={(event) => setContent(event.target.value)}
            />
            <footer className="writing-editor-foot">
              <span>
                英文词 {counts.words} · 中文 {counts.native} 字 · 目标 {rangeText}
              </span>
              <span>{panel ? `已保存 v${panel.draft.version}` : "未开始会话"}</span>
            </footer>
            {usage ? (
              <div className="writing-usage-strip" data-testid="writing-usage-summary">
                <span>插入 {usage.inserted_items}</span>
                <span>用上 {usage.used_items}</span>
                <span>复用率 {percent(usage.reuse_rate)}</span>
                <span>目标覆盖 {percent(usage.target_coverage)}</span>
              </div>
            ) : null}
          </section>

          <MetricsPanel metrics={metrics} />

          <section className="panel writing-feedback" data-testid="writing-feedback">
            <header className="panel-head">
              <div>
                <p className="eyebrow">RULE FEEDBACK</p>
                <h3>本轮建议</h3>
              </div>
              <span className="chip chip-quiet">最多 2 条</span>
            </header>
            {(panel?.feedback ?? []).length > 0 ? (
              <div className="writing-feedback-list">
                {(panel?.feedback ?? []).map((feedback) => (
                  <FeedbackCard
                    key={feedback.id}
                    feedback={feedback}
                    busy={busy === `feedback-${feedback.id}`}
                    onAction={(action) => void actOnFeedback(feedback, action)}
                  />
                ))}
              </div>
            ) : (
              <p className="empty-note">保存并评估后，会针对母语占比、目标覆盖、重复、句长或拼写给出 1–2 条可执行建议。</p>
            )}
          </section>

          <section className="panel writing-history" data-testid="writing-history">
            <header className="panel-head">
              <div>
                <p className="eyebrow">VERSIONS & TREND</p>
                <h3>版本历史与趋势</h3>
              </div>
              <span className="chip chip-quiet">{revisions.length} 个版本</span>
            </header>
            {revisions.length > 0 ? (
              <>
                <div className="writing-revision-list">
                  {revisions.map((revision) => (
                    <button
                      key={revision.id}
                      type="button"
                      className={selectedRevision?.id === revision.id ? "active" : ""}
                      onClick={() => setSelectedRevisionId(revision.id)}
                    >
                      <b>v{revision.version}</b>
                      <span>{revision.word_count} 词</span>
                      <small>{shortDate(revision.created_at)}</small>
                    </button>
                  ))}
                </div>
                {selectedRevision ? (
                  <RevisionCompare
                    revision={selectedRevision}
                    previous={previousRevision}
                    onLoad={(revision) => {
                      setContent(revision.content);
                      setNotice(`已载入版本 ${revision.version}；保存会生成新的版本。`);
                    }}
                  />
                ) : null}
                {(panel?.trend.length ?? 0) > 0 ? (
                  <div className="writing-trend" data-testid="writing-trend">
                    <div>
                      <span>母语占比趋势</span>
                      <Sparkline
                        values={(panel?.trend ?? []).map((point) => point.native_ratio ?? 0)}
                        color="var(--accent)"
                      />
                    </div>
                    <div>
                      <span>目标覆盖趋势</span>
                      <Sparkline
                        values={(panel?.trend ?? []).map((point) => point.target_coverage ?? 0)}
                        color="#2f8f6b"
                      />
                    </div>
                    <div>
                      <span>词数趋势</span>
                      <Sparkline values={(panel?.trend ?? []).map((point) => point.word_count)} color="#7b61c9" />
                    </div>
                  </div>
                ) : null}
              </>
            ) : (
              <p className="empty-note">保存第一版后会出现版本记录；每次评估会向趋势图追加一个点。</p>
            )}
            {usage && usage.targets.length > 0 ? (
              <div className="writing-target-progress">
                <b>任务目标进度</b>
                <ul>
                  {usage.targets.map((target) => (
                    <li key={target.text} className={target.present ? "present" : "missing"}>
                      <span>{target.present ? "✓" : "○"}</span>
                      {target.text}
                      {target.source_module ? <small>{MODULE_LABEL[target.source_module]}</small> : null}
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
            {usage && usage.by_module ? (
              <div className="writing-module-usage">
                {MODULE_ORDER.map((module) => {
                  const bucket = usage.by_module[module] ?? { inserted: 0, used: 0 };
                  return (
                    <span key={module}>
                      {MODULE_LABEL[module]} {bucket.used}/{bucket.inserted}
                    </span>
                  );
                })}
              </div>
            ) : null}
          </section>
        </div>
      </div>
    </div>
  );
}
