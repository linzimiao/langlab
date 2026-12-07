import { useMemo, useState } from "react";
import { formatDuration } from "../../core/lib";
import type { EventType, MindMapBranch, Preview } from "../../core/types";

type Tab = "overview" | "structure" | "quiz" | "map" | "glossary";

interface Props {
  preview: Preview;
  onStart: () => void;
  onSkip: (reasonCode: string, reason: string) => void;
  onTrack: (type: EventType, payload?: Record<string, unknown>, reasonCode?: string) => void;
  onQuizResult?: (result: { answered: number; correct: number; total: number }) => void;
}

const TABS: { id: Tab; label: string }[] = [
  { id: "overview", label: "概览" },
  { id: "structure", label: "结构" },
  { id: "quiz", label: "小测" },
  { id: "map", label: "思维导图" },
  { id: "glossary", label: "词汇" },
];

const SKIP_REASONS = [
  { code: "know_topic", label: "我已经了解这个话题" },
  { code: "just_listen", label: "只想直接听声音" },
  { code: "too_long", label: "预看内容太长" },
  { code: "not_helpful", label: "预看对我帮助不大" },
  { code: "other", label: "其他原因" },
];

function Branch({ branch, depth = 0 }: { branch: MindMapBranch; depth?: number }) {
  return (
    <li className={`mm-branch depth-${depth}`}>
      <span className="mm-label">{branch.label}</span>
      {branch.note ? <span className="mm-note">{branch.note}</span> : null}
      {branch.children?.length ? (
        <ul>
          {branch.children.map((child, index) => (
            <Branch key={`${child.label}-${index}`} branch={child} depth={depth + 1} />
          ))}
        </ul>
      ) : null}
    </li>
  );
}

export function PreviewGate({ preview, onStart, onSkip, onTrack, onQuizResult }: Props) {
  const [tab, setTab] = useState<Tab>("overview");
  const [answers, setAnswers] = useState<Record<number, number>>({});
  const [reason, setReason] = useState("know_topic");
  const [customReason, setCustomReason] = useState("");
  const [showSkip, setShowSkip] = useState(false);

  const answeredCount = useMemo(() => Object.keys(answers).length, [answers]);

  const chooseTab = (next: Tab) => {
    setTab(next);
    onTrack("preview_section", { section: next });
  };

  const answer = (questionIndex: number, choice: number, correct: number | undefined) => {
    if (answers[questionIndex] !== undefined) return;
    const nextAnswers = { ...answers, [questionIndex]: choice };
    setAnswers(nextAnswers);
    if (onQuizResult) {
      const answered = Object.keys(nextAnswers).length;
      const correctCount = preview.quiz.reduce(
        (total, question, index) => total + (nextAnswers[index] === question.answer_index ? 1 : 0),
        0,
      );
      onQuizResult({ answered, correct: correctCount, total: preview.quiz.length });
    }
    onTrack("preview_quiz_answer", {
      question_index: questionIndex,
      choice,
      correct: correct !== undefined ? choice === correct : null,
    });
  };

  const skip = () => {
    const label = SKIP_REASONS.find((item) => item.code === reason)?.label ?? "其他原因";
    const text = reason === "other" ? customReason.trim() || label : label;
    onSkip(reason, text);
  };

  return (
    <section className="preview-gate" aria-label="可理解性预看">
      <header className="preview-head">
        <div>
          <p className="eyebrow">COMPREHENSION PREVIEW · 可理解性预看</p>
          <h2>{preview.title}</h2>
        </div>
        <div className="preview-meta">
          <span className="chip">约 {preview.estimated_seconds ? Math.round(preview.estimated_seconds / 60) : 4} 分钟</span>
          <span className="chip chip-quiet">可跳过</span>
        </div>
      </header>

      <nav className="preview-tabs" aria-label="预看栏目">
        {TABS.map((item) => (
          <button
            key={item.id}
            type="button"
            className={tab === item.id ? "tab active" : "tab"}
            onClick={() => chooseTab(item.id)}
          >
            {item.label}
          </button>
        ))}
      </nav>

      <div className="preview-body">
        {tab === "overview" ? (
          <div className="preview-overview">
            <p className="preview-summary">{preview.summary}</p>
            <div className="key-points">
              {preview.key_points.slice(0, 4).map((point, index) => (
                <article key={`${point.text}-${index}`} className="key-point">
                  <span className="kp-index">{String(index + 1).padStart(2, "0")}</span>
                  <div>
                    <p className="kp-text">{point.text}</p>
                    {point.standard ? <p className="kp-line">{point.standard}</p> : null}
                  </div>
                </article>
              ))}
            </div>
            <p className="preview-hint">
              先建立内容图式，再进入精听。预看不会计分，跳过也只记录原因，用于之后改进推荐。
            </p>
          </div>
        ) : null}

        {tab === "structure" ? (
          <ol className="structure-list">
            {preview.structure.map((section, index) => (
              <li key={`${section.label}-${index}`}>
                <div className="structure-time">
                  {typeof section.start === "number" ? formatDuration(section.start) : "--:--"}
                </div>
                <div>
                  <p className="structure-label">{section.label}</p>
                  <p className="structure-gist">{section.gist ?? section.text}</p>
                </div>
              </li>
            ))}
          </ol>
        ) : null}

        {tab === "quiz" ? (
          <div className="quiz-list">
            <p className="quiz-progress">已作答 {answeredCount} / {preview.quiz.length}</p>
            {preview.quiz.map((question, questionIndex) => {
              const chosen = answers[questionIndex];
              const done = chosen !== undefined;
              return (
                <article key={question.id ?? questionIndex} className="quiz-card">
                  <p className="quiz-question">
                    <span>{String(questionIndex + 1).padStart(2, "0")}</span>
                    {question.question}
                  </p>
                  <div className="quiz-options">
                    {(question.options ?? []).map((option, optionIndex) => {
                      const correct = question.answer_index === optionIndex;
                      const state = !done ? "" : correct ? "correct" : chosen === optionIndex ? "wrong" : "muted";
                      return (
                        <button
                          key={option}
                          type="button"
                          className={`quiz-option ${state}`}
                          disabled={done}
                          onClick={() => answer(questionIndex, optionIndex, question.answer_index)}
                        >
                          {String.fromCharCode(65 + optionIndex)}. {option}
                        </button>
                      );
                    })}
                  </div>
                  {done && question.explanation ? <p className="quiz-explanation">{question.explanation}</p> : null}
                </article>
              );
            })}
          </div>
        ) : null}

        {tab === "map" ? (
          <div className="mind-map">
            <div className="mm-root">{preview.mind_map.root}</div>
            <ul>
              {(preview.mind_map.branches ?? []).map((branch, index) => (
                <Branch key={`${branch.label}-${index}`} branch={branch} />
              ))}
            </ul>
          </div>
        ) : null}

        {tab === "glossary" ? (
          <div className="glossary">
            {preview.glossary.map((item) => (
              <div key={item.term} className="glossary-item">
                <p className="glossary-term">{item.term}</p>
                <p className="glossary-zh">{item.zh}</p>
                <p className="glossary-note">{item.note}</p>
              </div>
            ))}
          </div>
        ) : null}
      </div>

      <footer className="preview-actions">
        <button type="button" className="btn btn-primary" onClick={onStart}>
          看完了，开始精听
        </button>
        {!showSkip ? (
          <button type="button" className="btn btn-ghost" onClick={() => setShowSkip(true)}>
            跳过预看
          </button>
        ) : (
          <div className="skip-panel">
            <label>
              跳过的原因
              <select value={reason} onChange={(event) => setReason(event.target.value)}>
                {SKIP_REASONS.map((item) => (
                  <option key={item.code} value={item.code}>
                    {item.label}
                  </option>
                ))}
              </select>
            </label>
            {reason === "other" ? (
              <input
                type="text"
                value={customReason}
                maxLength={80}
                placeholder="用一句话说明（可选）"
                onChange={(event) => setCustomReason(event.target.value)}
              />
            ) : null}
            <button type="button" className="btn btn-secondary" onClick={skip}>
              确认跳过
            </button>
          </div>
        )}
      </footer>
    </section>
  );
}
