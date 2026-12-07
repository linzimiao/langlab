import type { OnboardingController } from "./useOnboarding";
import type { OnboardingModule } from "../../core/types";

const COPY: Record<
  OnboardingModule,
  { eyebrow: string; title: string; steps: string[]; start: string }
> = {
  listening: {
    eyebrow: "首次使用 · 听力工作区",
    title: "先把舞台固定住，再逐句跟听",
    steps: [
      "视频与特效字幕固定在顶部，播放或点侧栏不会把整页滚走。",
      "右侧句子模块就是逐字稿；「跟随播放」会在自己的容器内高亮并滚动。",
      "点任意句子、语块或词，只在当前工作区定位并循环，详情收进「七层标注」抽屉。",
    ],
    start: "开始跟听",
  },
  reading: {
    eyebrow: "首次使用 · 阅读工作区",
    title: "左边看原文，右边读三层",
    steps: [
      "媒体与字幕固定在左侧，文本在自己的区域滚动，不互相跳页。",
      "点击 token 只更新选中锚点，详情与方法收进折叠区。",
      "原文、清洗和书面层可以随时切换，不会打断当前位置。",
    ],
    start: "开始阅读",
  },
  speaking: {
    eyebrow: "首次使用 · 口语工作区",
    title: "参考片段固定，录音与评分各就各位",
    steps: [
      "参考片段固定在左侧，录音、评分与历史在右侧独立滚动。",
      "点击「播放参考」只影响当前片段，不会把页面滚到评分卡。",
      "基线与限制收进折叠区，需要时再展开。",
    ],
    start: "开始跟读",
  },
  writing: {
    eyebrow: "首次使用 · 写作工作区",
    title: "任务固定，草稿与反馈并排推进",
    steps: [
      "任务卡固定在左侧，草稿和反馈在右侧独立滚动。",
      "插入已学表达只更新草稿，不会把页面跳到历史版本。",
      "版本趋势与来源说明收进折叠区，默认保持写作专注。",
    ],
    start: "开始写作",
  },
};

export function OnboardingCard({
  moduleId,
  controller,
}: {
  moduleId: OnboardingModule;
  controller: OnboardingController;
}) {
  if (!controller.visible) return null;
  const copy = COPY[moduleId];
  return (
    <section
      className="onboarding-card"
      data-testid="onboarding-card"
      data-module={moduleId}
      role="dialog"
      aria-modal="false"
      aria-labelledby={`onboarding-title-${moduleId}`}
    >
      <div className="onboarding-copy">
        <p className="eyebrow">{copy.eyebrow}</p>
        <h3 id={`onboarding-title-${moduleId}`}>{copy.title}</h3>
        <ol className="onboarding-steps">
          {copy.steps.map((step) => (
            <li key={step}>{step}</li>
          ))}
        </ol>
      </div>
      <div className="onboarding-actions">
        <button
          type="button"
          className="btn btn-primary"
          data-testid="onboarding-complete"
          disabled={controller.pending}
          onClick={() => void controller.complete()}
        >
          {copy.start}
        </button>
        <button
          type="button"
          className="btn btn-ghost"
          data-testid="onboarding-skip"
          disabled={controller.pending}
          onClick={() => void controller.skip()}
        >
          跳过
        </button>
        <p>每个用户 · 素材 · 模块只出现一次，可从顶部菜单重新打开。</p>
      </div>
    </section>
  );
}
