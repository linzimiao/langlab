import { useEffect, useMemo, useState } from "react";
import { CapabilityCard } from "../../core/CapabilityCard";
import { api } from "../../core/api";
import type { Capability, WritingPrompt } from "../../core/types";

interface Props {
  capability?: Capability;
}

interface Criterion {
  name: string;
  weight: number;
  checks?: string[];
}

function criteriaOf(prompt: WritingPrompt | null): Criterion[] {
  const raw = prompt?.rubric.criteria;
  return Array.isArray(raw) ? (raw as Criterion[]) : [];
}

function countWords(text: string): number {
  return text.trim() ? text.trim().split(/\s+/).length : 0;
}

export function WritingPage({ capability }: Props) {
  const [prompts, setPrompts] = useState<WritingPrompt[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [checked, setChecked] = useState<Record<string, boolean>>({});
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .writingPrompts()
      .then((items) => {
        if (cancelled) return;
        setPrompts(items);
        setSelectedId(items[0]?.id ?? null);
      })
      .catch((cause: unknown) => {
        if (!cancelled) setError(cause instanceof Error ? cause.message : "加载写作任务失败");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const selected = useMemo(
    () => prompts.find((prompt) => prompt.id === selectedId) ?? null,
    [prompts, selectedId],
  );
  const criteria = useMemo(() => criteriaOf(selected), [selected]);
  const words = countWords(draft);

  return (
    <div className="domain-page">
      <header className="page-hero">
        <div className="hero-copy">
          <p className="eyebrow">WRITING · PHASE 2</p>
          <h1>写作：用复述把输入变成输出</h1>
          <p className="hero-summary">
            写作任务与听力片段同源：先精听，再复述。评分标准以权重和检查项显式写出，
            让写作者知道「好」具体指什么。自动批改与教师反馈将在阶段 2 接入。
          </p>
          <div className="hero-meta">
            <span className="chip">{selected?.genre ?? "retell"} 体裁</span>
            <span className="chip chip-quiet">{selected?.level ?? "B1"} 难度</span>
            <span className="chip chip-quiet">同源于 segment_id</span>
          </div>
        </div>
      </header>

      <CapabilityCard
        capability={capability}
        title="Writing 领域服务"
        description="prompts · rubric · 练习记录与自动反馈待接入"
      />

      <div className="split-grid">
        <section className="panel">
          <header className="panel-head">
            <div>
              <p className="eyebrow">WRITING PROMPT</p>
              <h3>{selected?.title ?? "写作任务"}</h3>
            </div>
            {prompts.length > 1 ? (
              <select
                className="segment-select"
                value={selectedId ?? ""}
                onChange={(event) => {
                  setSelectedId(event.target.value);
                  setDraft("");
                  setChecked({});
                }}
              >
                {prompts.map((prompt) => (
                  <option key={prompt.id} value={prompt.id}>
                    {prompt.title}
                  </option>
                ))}
              </select>
            ) : null}
          </header>

          {error ? <p className="empty-note">{error}</p> : null}
          {!error && prompts.length === 0 ? (
            <p className="empty-note">暂无写作任务。运行 make seed-domains 后会从 Segment 01 生成一个复述任务。</p>
          ) : null}

          {selected ? (
            <>
              <p className="writing-brief">{selected.prompt}</p>

              <div className="rubric">
                <p className="eyebrow">RUBRIC · 评分标准</p>
                <div className="rubric-list">
                  {criteria.map((criterion) => (
                    <article key={criterion.name} className="rubric-item">
                      <div className="rubric-head">
                        <span className="rubric-name">{criterion.name}</span>
                        <span className="rubric-weight">{Math.round(criterion.weight * 100)}%</span>
                      </div>
                      <div className="rubric-bar">
                        <i style={{ width: `${Math.min(100, Math.max(0, criterion.weight * 100))}%` }} />
                      </div>
                      <ul className="rubric-checks">
                        {(criterion.checks ?? []).map((check) => (
                          <li key={check}>
                            <label>
                              <input
                                type="checkbox"
                                checked={Boolean(checked[`${criterion.name}:${check}`])}
                                onChange={(event) =>
                                  setChecked((current) => ({
                                    ...current,
                                    [`${criterion.name}:${check}`]: event.target.checked,
                                  }))
                                }
                              />
                              {check}
                            </label>
                          </li>
                        ))}
                      </ul>
                    </article>
                  ))}
                </div>
              </div>

              <label className="writing-editor">
                <span className="writing-editor-head">
                  <span>我的复述草稿</span>
                  <span className={words >= 120 && words <= 180 ? "word-count ok" : "word-count"}>
                    {words} / 建议 120–180 词
                  </span>
                </span>
                <textarea
                  value={draft}
                  rows={10}
                  lang="en"
                  placeholder="Write your retelling here. 先写清楚事件顺序，再检查时态与连接词。"
                  onChange={(event) => setDraft(event.target.value)}
                />
              </label>

              <div className="writing-actions">
                <button type="button" className="btn btn-primary" disabled>
                  提交并获取反馈 · 阶段 2 开放
                </button>
                <button type="button" className="btn btn-ghost" onClick={() => setDraft("")} disabled={!draft}>
                  清空草稿
                </button>
                <span className="panel-footnote">
                  草稿只保存在当前页面，不上传；提交接口将写入 <code>writing.submissions</code> 并要求登录与 CSRF。
                </span>
              </div>
            </>
          ) : null}
        </section>

        <aside className="panel">
          <p className="eyebrow">WRITING LOOP</p>
          <h3>从听读到写作的闭环</h3>
          <ol className="step-list">
            <li>
              <b>输入</b>
              <span>在听力板块完成至少一遍完整播放，标记 3 个可复用表达。</span>
            </li>
            <li>
              <b>复述</b>
              <span>不看原文，用 10 分钟写出「谁、想做什么、遇到什么、结果如何」。</span>
            </li>
            <li>
              <b>对照</b>
              <span>回看原文，只修改信息遗漏与明显语法问题，不追求逐句替换。</span>
            </li>
            <li>
              <b>复用</b>
              <span>把新学表达加入复习队列，与听力中的发音锚点关联。</span>
            </li>
          </ol>
          <p className="panel-footnote">
            设计要点：评分标准先行、任务与素材同源、草稿本地保留。这样阶段 2 接入自动批改时，
            反馈可以落到具体检查项，而不是一个难以解释的分数。
          </p>
        </aside>
      </div>
    </div>
  );
}
