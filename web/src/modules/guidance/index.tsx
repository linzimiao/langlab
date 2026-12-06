import type { ModuleComponentProps, ModuleDefinition } from "../../core/modules/types";

function GuidancePage({ module }: ModuleComponentProps) {
  return (
    <div className="module-placeholder">
      <p className="eyebrow">GUIDANCE · {module.version}</p>
      <h1>引导模块：下一步做什么</h1>
      <p>
        引导模块负责把听力、口语、阅读、写作的表现汇总成可解释的下一步建议。当前阶段 0–2
        只注册模块、声明依赖与插槽，不接入 LLM，也不做评分。
      </p>
      <div className="placeholder-grid">
        <section>
          <h3>已冻结的接口</h3>
          <ul>
            <li>
              <code>language.pack</code> 端口：按目标语言读取能力与文案。
            </li>
            <li>
              <code>guidance.panel</code> 插槽：其他模块可在此展示引导卡片。
            </li>
            <li>模块清单声明 <code>requires: [listening]</code> 与占位状态。</li>
          </ul>
        </section>
        <section>
          <h3>后续阶段</h3>
          <ul>
            <li>阶段 3：规则型建议（复习、难度、循环次数）。</li>
            <li>阶段 4：可解释推荐与 A/B 评估。</li>
            <li>LLM 引导单独评审，不进入本轮范围。</li>
          </ul>
        </section>
      </div>
    </div>
  );
}

function GuidancePanel() {
  return (
    <section className="guidance-slot">
      <p className="eyebrow">GUIDANCE · SLOT</p>
      <p>
        引导模块通过 <code>guidance.panel</code> 插槽出现。当前为占位卡片，不会请求任何评分或 LLM 服务。
      </p>
    </section>
  );
}

export const guidanceModule: ModuleDefinition = {
  id: "guidance",
  version: "0.3.0",
  kind: "support",
  status: "placeholder",
  nav: { label: "引导", english: "Guidance", order: 60 },
  requires: ["listening"],
  Component: GuidancePage,
  slots: [{ id: "guidance.panel", component: GuidancePanel, priority: 40 }],
};
