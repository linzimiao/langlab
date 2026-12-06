import { useEffect, useState } from "react";
import { CapabilityCard } from "../../core/CapabilityCard";
import { api } from "../../core/api";
import { formatTime } from "../../core/lib";
import type { Capability, SpeakingPrompt } from "../../core/types";

interface Props {
  capability?: Capability;
}

export function SpeakingPage({ capability }: Props) {
  const [prompts, setPrompts] = useState<SpeakingPrompt[]>([]);
  const [selected, setSelected] = useState<SpeakingPrompt | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .speakingPrompts(12)
      .then((items) => {
        if (cancelled) return;
        setPrompts(items);
        setSelected(items[0] ?? null);
      })
      .catch((cause: unknown) => {
        if (!cancelled) setError(cause instanceof Error ? cause.message : "加载跟读句失败");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div className="domain-page">
      <header className="page-hero">
        <div className="hero-copy">
          <p className="eyebrow">SPEAKING · PHASE 2</p>
          <h1>口语：把听懂的句子说出来</h1>
          <p className="hero-summary">
            口语板块复用听力已校对好的句子锚点作为跟读提示。录音、发音评分与反馈将在阶段 2 接入；
            当前先验证四域解耦、句子级素材复用与权限边界。
          </p>
          <div className="hero-meta">
            <span className="chip">跟读提示来自 core.alignment_units</span>
            <span className="chip chip-quiet">pronunciation_events 已建模</span>
          </div>
        </div>
      </header>

      <CapabilityCard
        capability={capability}
        title="Speaking 领域服务"
        description="shadowing prompts · pronunciation events · 评分适配器待接入"
      />

      <div className="split-grid">
        <section className="panel">
          <header className="panel-head">
            <div>
              <p className="eyebrow">SHADOWING PROMPTS</p>
              <h3>可跟读句子</h3>
            </div>
            <span className="chip chip-quiet">{prompts.length} 条</span>
          </header>
          {error ? <p className="empty-note">{error}</p> : null}
          <div className="prompt-list">
            {prompts.map((prompt, index) => (
              <button
                key={prompt.id}
                type="button"
                className={selected?.id === prompt.id ? "prompt-row active" : "prompt-row"}
                onClick={() => setSelected(prompt)}
              >
                <span className="prompt-index">{String(index + 1).padStart(2, "0")}</span>
                <span className="prompt-body">
                  <span className="prompt-text" lang="en">
                    {prompt.text}
                  </span>
                  {prompt.spoken_text && prompt.spoken_text !== prompt.text ? (
                    <span className="prompt-spoken" lang="en">
                      {prompt.spoken_text}
                    </span>
                  ) : null}
                </span>
                <span className="prompt-meta">
                  {prompt.speaker} · {formatTime(prompt.start_seconds)}–{formatTime(prompt.end_seconds)}
                </span>
              </button>
            ))}
          </div>
        </section>

        <aside className="panel">
          <p className="eyebrow">PRACTICE DESIGN</p>
          <h3>一次跟读的四个步骤</h3>
          {selected ? (
            <div className="shadow-card">
              <p className="shadow-source">{selected.source_title}</p>
              <p className="shadow-text" lang="en">
                {selected.text}
              </p>
              {selected.spoken_text ? (
                <p className="shadow-spoken" lang="en">
                  口语形式：{selected.spoken_text}
                </p>
              ) : null}
              <p className="shadow-time">
                {selected.speaker} · {selected.duration_seconds.toFixed(1)} 秒
              </p>
            </div>
          ) : (
            <p className="empty-note">选择左侧任意句子开始。</p>
          )}
          <ol className="step-list">
            <li>
              <b>听</b>
              <span>先回到听力板块，循环该句 2–3 次。</span>
            </li>
            <li>
              <b>拆</b>
              <span>看口语缩减形式，标记弱读、连读与缩略。</span>
            </li>
            <li>
              <b>跟</b>
              <span>延迟 0.5 秒影子跟读，录下自己的声音。</span>
            </li>
            <li>
              <b>比</b>
              <span>对照原音，关注重音与节奏，而不是逐字清晰。</span>
            </li>
          </ol>
          <button type="button" className="btn btn-primary" disabled>
            录音与评分 · 阶段 2 开放
          </button>
          <p className="panel-footnote">
            权限边界：录音与评分将要求登录会话与 CSRF；匿名用户只可浏览提示语，不写入发音事件。
          </p>
        </aside>
      </div>
    </div>
  );
}
