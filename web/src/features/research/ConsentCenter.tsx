import { useEffect, useState } from "react";
import { anonymousId } from "../../core/anonymous";
import { api, ApiError } from "../../core/api";
import type { ResearchConsent, ResearchMetric } from "../../core/types";
import { uuid } from "../../core/lib";

const DATA_USES = [
  {
    id: "learning_analytics",
    label: "学习分析",
    detail: "用假名研究 ID 分析练习表现与学习路径，不进入教学评分。",
  },
  {
    id: "research_exports",
    label: "脱敏研究导出",
    detail: "生成只含 research_id 的 Parquet 数据，供 DuckDB 基线分析。",
  },
  {
    id: "contact_for_followup",
    label: "联系我参加后续研究",
    detail: "可选填邮箱；邮箱加密存放在独立 PII 保险库，不参与分析导出。",
  },
];

const RETENTION_OPTIONS = [30, 90, 180, 365, 730];

const STATUS_LABEL: Record<string, string> = {
  not_consented: "尚未选择",
  opted_in: "已参与",
  opted_out: "已退出",
  withdrawn: "已撤回",
};

function formatDate(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function ConsentCenter() {
  const [anonymous] = useState(() => anonymousId());
  const [consent, setConsent] = useState<ResearchConsent | null>(null);
  const [metrics, setMetrics] = useState<ResearchMetric[]>([]);
  const [selectedUses, setSelectedUses] = useState<string[]>([
    "learning_analytics",
    "research_exports",
  ]);
  const [retention, setRetention] = useState(180);
  const [email, setEmail] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    Promise.all([api.researchConsent(anonymous), api.researchMetrics()])
      .then(([current, dictionary]) => {
        if (cancelled) return;
        setConsent(current);
        setMetrics(dictionary);
        if (current.data_uses.length > 0) setSelectedUses(current.data_uses);
        if (current.retention_days) setRetention(current.retention_days);
      })
      .catch((cause: unknown) => {
        if (!cancelled) setError(cause instanceof Error ? cause.message : "加载同意状态失败");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [anonymous]);

  function toggleUse(id: string) {
    setSelectedUses((current) =>
      current.includes(id) ? current.filter((item) => item !== id) : [...current, id],
    );
  }

  async function submit(action: "opt_in" | "opt_out" | "withdraw" | "retention_update") {
    setSaving(action);
    setError(null);
    setNotice(null);
    let payload: Parameters<typeof api.researchConsentUpdate>[0] = {
      action,
      anonymous_id: anonymous,
      client_event_id: uuid(),
      source: "consent_center",
    };
    if (action === "opt_in") {
      payload = {
        ...payload,
        data_uses: selectedUses,
        retention_days: retention,
        ...(email.trim() && selectedUses.includes("contact_for_followup")
          ? { contact_email: email.trim() }
          : {}),
      };
    }
    if (action === "retention_update") {
      payload = { ...payload, retention_days: retention };
    }
    try {
      const next = await api.researchConsentUpdate(payload);
      setConsent(next);
      setEmail("");
      if (next.data_uses.length > 0) setSelectedUses(next.data_uses);
      if (next.retention_days) setRetention(next.retention_days);
      const messages: Record<string, string> = {
        opt_in: "参与设置已保存；正常学习功能不受影响。",
        opt_out: "已退出研究；既有学习记录仍可正常使用。",
        withdraw: "同意已撤回；后续导出不再包含你的 research_id。",
        retention_update: "保留期已更新。",
      };
      setNotice(messages[action]);
    } catch (cause: unknown) {
      setError(cause instanceof ApiError ? cause.message : "保存同意设置失败");
    } finally {
      setSaving(null);
    }
  }

  const status = consent?.status ?? "not_consented";
  const optedIn = status === "opted_in";
  const northStar = metrics.find((metric) => metric.kind === "north_star");
  const guardrails = metrics.filter((metric) => metric.kind === "guardrail");

  return (
    <div className="research-consent-layout">
      <section className="panel consent-card">
        <header className="panel-head">
          <div>
            <p className="eyebrow">CONSENT CENTER · R0</p>
            <h2>研究参与设置</h2>
            <p className="consent-lead">
              研究数据只使用假名 <code>research_id</code>，与账号和邮箱分开保存。参与、退出或撤回都不会改变课程与练习功能。
            </p>
          </div>
          <span className={`consent-status ${status}`}>{STATUS_LABEL[status] ?? status}</span>
        </header>

        {loading ? <p className="empty-note">正在读取同意状态…</p> : null}
        {error ? <p className="form-error" role="alert">{error}</p> : null}
        {notice ? <p className="form-notice" role="status">{notice}</p> : null}

        <div className="consent-meta">
          <div>
            <span>研究 ID</span>
            <b>{consent?.research_id ?? "选择参与后生成"}</b>
          </div>
          <div>
            <span>政策版本</span>
            <b>{consent?.policy_version ?? "r0-1.0"}</b>
          </div>
          <div>
            <span>生效时间</span>
            <b>{formatDate(consent?.effective_at ?? null)}</b>
          </div>
          <div>
            <span>保留到期</span>
            <b>{formatDate(consent?.expires_at ?? null)}</b>
          </div>
        </div>

        <div className="consent-block">
          <h3>数据用途</h3>
          <div className="consent-uses">
            {DATA_USES.map((item) => (
              <label key={item.id} className={`use-option${selectedUses.includes(item.id) ? " checked" : ""}`}>
                <input
                  type="checkbox"
                  checked={selectedUses.includes(item.id)}
                  onChange={() => toggleUse(item.id)}
                  disabled={saving !== null}
                />
                <span>
                  <b>{item.label}</b>
                  <small>{item.detail}</small>
                </span>
              </label>
            ))}
          </div>
        </div>

        <div className="consent-block consent-retention">
          <label>
            <span>数据保留期</span>
            <select
              value={retention}
              onChange={(event) => setRetention(Number(event.target.value))}
              disabled={saving !== null}
            >
              {RETENTION_OPTIONS.map((days) => (
                <option key={days} value={days}>
                  {days} 天
                </option>
              ))}
            </select>
          </label>
          <label className="consent-email">
            <span>联系邮箱（可选，仅用于后续研究邀请）</span>
            <input
              type="email"
              value={email}
              placeholder="you@example.com"
              onChange={(event) => setEmail(event.target.value)}
              disabled={saving !== null || !selectedUses.includes("contact_for_followup")}
            />
          </label>
        </div>

        <div className="consent-actions">
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => void submit("opt_in")}
            disabled={saving !== null}
          >
            {optedIn ? "保存参与设置" : status === "withdrawn" ? "重新参与研究" : "参与研究"}
          </button>
          {optedIn ? (
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => void submit("retention_update")}
              disabled={saving !== null}
            >
              仅更新保留期
            </button>
          ) : null}
          <button
            type="button"
            className="btn btn-ghost"
            onClick={() => void submit("opt_out")}
            disabled={saving !== null || status === "opted_out"}
          >
            退出研究
          </button>
          <button
            type="button"
            className="btn btn-ghost danger"
            onClick={() => void submit("withdraw")}
            disabled={saving !== null || status === "withdrawn"}
          >
            撤回同意
          </button>
        </div>

        <p className="consent-fineprint">
          退出研究只停止后续分析使用；撤回同意会记录补偿性审计事件。学习记录、评分和课程进度不依赖研究同意。
        </p>
      </section>

      <aside className="consent-side">
        <section className="panel">
          <p className="eyebrow">WHAT R0 MEASURES</p>
          <h3>{northStar?.name ?? "每学习小时带来的延迟保持增益"}</h3>
          <p className="consent-side-copy">
            {northStar?.description ??
              "标准化延迟测评增益除以有效学习小时数；R0 只建立字典和快照，不做因果结论。"}
          </p>
          <dl className="metric-facts">
            <div>
              <dt>分子</dt>
              <dd>{northStar?.numerator ?? "sum(delayed - pre)"}</dd>
            </div>
            <div>
              <dt>分母</dt>
              <dd>{northStar?.denominator ?? "sum(study_hours)"}</dd>
            </div>
            <div>
              <dt>观察窗口</dt>
              <dd>{northStar?.window ?? "90 天滚动队列"}</dd>
            </div>
          </dl>
        </section>

        <section className="panel">
          <p className="eyebrow">GUARDRAILS</p>
          <h3>研究不越过教学边界</h3>
          <ul className="plain-list">
            {guardrails.slice(0, 4).map((metric) => (
              <li key={metric.key}>
                <b>{metric.name}</b>
                <span>{metric.formula}</span>
              </li>
            ))}
          </ul>
        </section>

        <section className="panel research-note">
          <p className="eyebrow">PRIVACY BY DEFAULT</p>
          <p>
            分析连接只读，导出默认只包含同意主体且已脱敏；PII 保险库单独加密，不进入 Parquet。管理员看板同样不展示
            user_id、邮箱或匿名 ID。
          </p>
        </section>
      </aside>
    </div>
  );
}
