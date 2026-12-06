import { useState } from "react";
import type { ModuleComponentProps } from "../../core/modules/types";
import { AdminDashboard } from "./AdminDashboard";
import { ConsentCenter } from "./ConsentCenter";
import "./research.css";

type ResearchTab = "consent" | "dashboard";

export function ResearchPage({ module }: ModuleComponentProps) {
  const [tab, setTab] = useState<ResearchTab>("consent");

  return (
    <section className="research-page">
      <header className="research-hero">
        <div>
          <p className="eyebrow">RESEARCH · R0 · v{module.version}</p>
          <h1>测量底座：先把数据说清楚</h1>
          <p className="research-lead">
            R0 只建立指标字典、假名事件、同意中心、质量检查、导出与实验分配基础设施。这里不展示因果结论，也不做自适应教学。
          </p>
        </div>
        <div className="research-hero-meta">
          <span>Postgres + Parquet + DuckDB</span>
          <span>默认脱敏</span>
          <span>只读分析连接</span>
        </div>
      </header>

      <div className="research-tabs" role="tablist" aria-label="研究模块视图">
        <button
          type="button"
          role="tab"
          aria-selected={tab === "consent"}
          className={tab === "consent" ? "research-tab active" : "research-tab"}
          onClick={() => setTab("consent")}
        >
          同意中心
          <small>参与者视角</small>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "dashboard"}
          className={tab === "dashboard" ? "research-tab active" : "research-tab"}
          onClick={() => setTab("dashboard")}
        >
          研究看板
          <small>管理员视图</small>
        </button>
      </div>

      {tab === "consent" ? <ConsentCenter /> : <AdminDashboard />}

      <footer className="research-footnote">
        <span>R0 边界：不做 LLM、不做因果推断、不做完整测评 UI、不建数据湖。</span>
        <span>指标字典 12 项 · 事件 schema v2 · 每日质量检查</span>
      </footer>
    </section>
  );
}
