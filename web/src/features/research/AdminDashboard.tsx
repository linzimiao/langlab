import { useCallback, useEffect, useMemo, useState } from "react";
import { api, ApiError } from "../../core/api";
import type { ResearchOverview } from "../../core/types";

const CHECK_LABELS: Record<string, string> = {
  "events.volume": "事件量",
  "events.missing_research_id": "缺失 research_id",
  "events.missing_session": "缺失会话",
  "events.invalid_schema": "非法 schema 版本",
  "events.clock_skew": "时钟偏移",
  "events.v2_missing_client_ts": "v2 缺 client_ts",
  "events.orphan_content": "孤儿内容",
  "events.orphan_annotation": "孤儿标注",
  "events.duplicate_attempts": "重复事件率",
  "events.volume_outlier": "事件量异常",
  "consent.policy_metadata": "同意政策元数据",
  "consent.withdrawal_spike": "撤回突增",
  "exports.missing_checksum": "导出校验和",
};

const STATUS_LABEL: Record<string, string> = {
  pass: "通过",
  warn: "警告",
  fail: "失败",
};

const MODULE_LABEL: Record<string, string> = {
  listening: "听力",
  speaking: "口语",
  speaking_attempts: "口语尝试",
  reading: "阅读",
  writing: "写作",
};

function pct(value: number | null): string {
  if (value === null || Number.isNaN(value)) return "—";
  return `${(value * 100).toFixed(1)}%`;
}

function shortDay(value: string): string {
  const date = new Date(`${value}T00:00:00`);
  if (Number.isNaN(date.getTime())) return value;
  return `${date.getMonth() + 1}/${date.getDate()}`;
}

function formatNumber(value: number | null): string {
  if (value === null || Number.isNaN(value)) return "—";
  if (Math.abs(value) >= 100) return value.toFixed(0);
  return value.toFixed(2);
}

function formatWhen(value: string | null): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function AdminDashboard() {
  const [days, setDays] = useState(7);
  const [data, setData] = useState<ResearchOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [authRequired, setAuthRequired] = useState(false);

  const load = useCallback(async (windowDays: number) => {
    setLoading(true);
    setError(null);
    try {
      const payload = await api.researchOverview(windowDays);
      setData(payload);
      setAuthRequired(false);
    } catch (cause: unknown) {
      if (cause instanceof ApiError && (cause.status === 401 || cause.status === 403)) {
        setAuthRequired(true);
        setData(null);
      } else {
        setError(cause instanceof Error ? cause.message : "加载研究看板失败");
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(days);
  }, [days, load]);

  const daily = useMemo(() => {
    if (!data) return [];
    const totals = new Map<string, number>();
    data.event_volume.forEach((row) => {
      totals.set(row.day, (totals.get(row.day) ?? 0) + row.events);
    });
    return Array.from(totals.entries())
      .sort(([left], [right]) => left.localeCompare(right))
      .slice(-14);
  }, [data]);

  const maxDaily = Math.max(1, ...daily.map(([, events]) => events));
  const eventTotal = data?.event_volume.reduce((sum, row) => sum + row.events, 0) ?? 0;
  const activeModules = new Set(data?.event_volume.map((row) => row.module_id) ?? []).size;
  const exposureTotal =
    data?.exposures.reduce((sum, row) => sum + row.count, 0) ??
    data?.experiments.reduce((sum, item) => sum + item.assignment_count, 0) ??
    0;
  const quality = data?.quality.summary ?? { pass: 0, warn: 0, fail: 0 };
  const orderedChecks = useMemo(() => {
    const weight: Record<string, number> = { fail: 0, warn: 1, pass: 2 };
    return [...(data?.quality.checks ?? [])].sort(
      (left, right) =>
        (weight[left.status] ?? 3) - (weight[right.status] ?? 3) ||
        left.check_key.localeCompare(right.check_key),
    );
  }, [data]);

  async function runQuality() {
    setRunning(true);
    setError(null);
    try {
      await api.researchRunQuality(new Date().toISOString().slice(0, 10));
      await load(days);
    } catch (cause: unknown) {
      if (cause instanceof ApiError && (cause.status === 401 || cause.status === 403)) {
        setAuthRequired(true);
      } else {
        setError(cause instanceof Error ? cause.message : "质量检查运行失败");
      }
    } finally {
      setRunning(false);
    }
  }

  if (authRequired) {
    return (
      <section className="panel admin-gate">
        <p className="eyebrow">ADMIN ONLY · R0</p>
        <h2>需要管理员会话</h2>
        <p>
          研究看板只对 <code>role=admin</code> 的已登录用户开放。请在同一浏览器完成管理员登录后重试；
          匿名请求不会返回任何聚合数据。
        </p>
        <div className="admin-gate-actions">
          <button type="button" className="btn btn-primary" onClick={() => void load(days)}>
            重试
          </button>
        </div>
      </section>
    );
  }

  return (
    <div className="admin-dashboard">
      <section className="panel admin-toolbar">
        <div>
          <p className="eyebrow">BASELINE DASHBOARD · R0</p>
          <h2>测量底座基线</h2>
          <p className="admin-subtitle">
            只展示聚合指标与假名统计，不包含 user_id、邮箱或单个 research_id。R0 为描述性基线。
          </p>
        </div>
        <div className="admin-actions">
          <label>
            <span>窗口</span>
            <select value={days} onChange={(event) => setDays(Number(event.target.value))}>
              <option value={7}>7 天</option>
              <option value={30}>30 天</option>
              <option value={90}>90 天</option>
            </select>
          </label>
          <button type="button" className="btn btn-secondary" onClick={() => void load(days)} disabled={loading}>
            刷新
          </button>
          <button type="button" className="btn btn-primary" onClick={() => void runQuality()} disabled={running || loading}>
            {running ? "运行中…" : "运行质量检查"}
          </button>
        </div>
      </section>

      {error ? <p className="form-error" role="alert">{error}</p> : null}
      {loading && !data ? <p className="empty-note">正在加载看板…</p> : null}

      {data ? (
        <>
          <div className="research-kpis">
            <article className="kpi">
              <span>事件量</span>
              <b>{eventTotal.toLocaleString("zh-CN")}</b>
              <small>{days} 天 · {activeModules} 个模块</small>
            </article>
            <article className="kpi">
              <span>同意率</span>
              <b>{pct(data.consent.consent_rate)}</b>
              <small>opted_in {data.consent.opted_in} / 有记录 {data.consent.with_consent_record}</small>
            </article>
            <article className="kpi">
              <span>实验暴露</span>
              <b>{exposureTotal.toLocaleString("zh-CN")}</b>
              <small>{data.experiments.length} 个实验</small>
            </article>
            <article className="kpi">
              <span>数据质量</span>
              <b className={quality.fail > 0 ? "kpi-danger" : "kpi-ok"}>{quality.fail} 失败</b>
              <small>
                {quality.pass} 通过 · {quality.warn} 警告
              </small>
            </article>
            <article className="kpi">
              <span>指标快照</span>
              <b>{data.metrics.length}</b>
              <small>最近 {formatWhen(data.quality.latest_run_at)}</small>
            </article>
            <article className="kpi">
              <span>已发布证据卡</span>
              <b>{data.findings.published.length}</b>
              <small>{data.exports.length} 次导出</small>
            </article>
          </div>

          <div className="research-dashboard-grid">
            <section className="panel">
              <header className="panel-head">
                <div>
                  <p className="eyebrow">EVENT VOLUME</p>
                  <h3>每日事件量</h3>
                </div>
                <span className="chip chip-quiet">{daily.length} 天有数据</span>
              </header>
              {daily.length === 0 ? (
                <p className="empty-note">窗口内没有事件。</p>
              ) : (
                <div className="volume-chart" role="img" aria-label="每日事件量柱状图">
                  {daily.map(([day, events]) => (
                    <div key={day} className="volume-column">
                      <span className="volume-value">{events}</span>
                      <div className="volume-track">
                        <div className="volume-bar" style={{ height: `${Math.max(6, (events / maxDaily) * 100)}%` }} />
                      </div>
                      <span className="volume-label">{shortDay(day)}</span>
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section className="panel">
              <header className="panel-head">
                <div>
                  <p className="eyebrow">MODULE USAGE</p>
                  <h3>模块使用</h3>
                </div>
              </header>
              <div className="usage-list">
                {data.module_usage.map((row) => {
                  const max = Math.max(1, ...data.module_usage.map((item) => item.sessions));
                  return (
                    <div key={row.module} className="usage-row">
                      <div className="usage-head">
                        <b>{MODULE_LABEL[row.module] ?? row.module}</b>
                        <span>
                          {row.sessions} 会话 · {row.subjects} 主体
                        </span>
                      </div>
                      <div className="usage-track">
                        <div className="usage-fill" style={{ width: `${Math.max(3, (row.sessions / max) * 100)}%` }} />
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>

            <section className="panel">
              <header className="panel-head">
                <div>
                  <p className="eyebrow">DATA QUALITY</p>
                  <h3>最近一次检查</h3>
                </div>
                <span className="chip chip-quiet">run {formatWhen(data.quality.latest_run_at)}</span>
              </header>
              <div className="quality-summary">
                <span className="quality-pill pass">{quality.pass} 通过</span>
                <span className="quality-pill warn">{quality.warn} 警告</span>
                <span className="quality-pill fail">{quality.fail} 失败</span>
              </div>
              <div className="quality-list">
                {orderedChecks.slice(0, 9).map((check) => (
                  <div key={`${check.check_key}-${check.module}`} className="quality-row">
                    <span className={`quality-dot ${check.status}`} />
                    <span className="quality-name">{CHECK_LABELS[check.check_key] ?? check.check_key}</span>
                    <span className="quality-observed">
                      {check.observed ?? "—"} / 期望 {check.expected ?? "—"}
                    </span>
                    <span className={`quality-tag ${check.status}`}>{STATUS_LABEL[check.status]}</span>
                  </div>
                ))}
              </div>
            </section>

            <section className="panel">
              <header className="panel-head">
                <div>
                  <p className="eyebrow">CONSENT</p>
                  <h3>同意状态</h3>
                </div>
                <span className="chip chip-quiet">rate {pct(data.consent.consent_rate)}</span>
              </header>
              <div className="consent-counts">
                <div>
                  <span>opted_in</span>
                  <b>{data.consent.opted_in}</b>
                </div>
                <div>
                  <span>opted_out</span>
                  <b>{data.consent.opted_out}</b>
                </div>
                <div>
                  <span>withdrawn</span>
                  <b>{data.consent.withdrawn}</b>
                </div>
                <div>
                  <span>not_consented</span>
                  <b>{data.consent.not_consented}</b>
                </div>
              </div>
              <p className="panel-note">
                同意率分母只包含有同意记录的主体；从未打开同意中心的主体单列为 not_consented。
              </p>
            </section>

            <section className="panel">
              <header className="panel-head">
                <div>
                  <p className="eyebrow">EXPERIMENTS</p>
                  <h3>实验与暴露</h3>
                </div>
              </header>
              <div className="experiment-list">
                {data.experiments.map((experiment) => (
                  <div key={experiment.key} className="experiment-row">
                    <div>
                      <b>{experiment.name}</b>
                      <small>
                        {experiment.key} · {experiment.status}
                      </small>
                    </div>
                    <span className="chip chip-quiet">{experiment.assignment_count} 分配</span>
                  </div>
                ))}
                {data.exposures.length === 0 ? <p className="empty-note">窗口内无暴露记录。</p> : null}
                {data.exposures.map((row) => (
                  <div key={`${row.experiment_key}-${row.variant_key}`} className="exposure-row">
                    <code>{row.experiment_key}</code>
                    <span>{row.variant_key}</span>
                    <b>{row.count}</b>
                  </div>
                ))}
              </div>
            </section>

            <section className="panel">
              <header className="panel-head">
                <div>
                  <p className="eyebrow">METRIC SNAPSHOTS</p>
                  <h3>指标字典快照</h3>
                </div>
              </header>
              {data.metrics.length === 0 ? (
                <p className="empty-note">尚未计算快照；运行质量检查不会自动生成指标快照。</p>
              ) : (
                <div className="research-table-wrap">
                  <table className="research-table">
                    <thead>
                      <tr>
                        <th>指标</th>
                        <th>周期</th>
                        <th>值</th>
                        <th>样本</th>
                        <th>状态</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.metrics.slice(0, 10).map((metric) => (
                        <tr key={`${metric.metric_key}-${metric.period_start}`}>
                          <td>
                            <b>{metric.name}</b>
                            <small>{metric.metric_key}</small>
                          </td>
                          <td>{metric.period_start}</td>
                          <td>{formatNumber(metric.value)}</td>
                          <td>{metric.sample_size}</td>
                          <td>
                            <span className={`quality-tag ${metric.status === "ok" ? "pass" : "warn"}`}>
                              {metric.status}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>

            <section className="panel">
              <header className="panel-head">
                <div>
                  <p className="eyebrow">EXPORTS</p>
                  <h3>脱敏导出</h3>
                </div>
              </header>
              {data.exports.length === 0 ? (
                <p className="empty-note">还没有记录导出。使用 <code>scripts/research_export.py</code> 生成。</p>
              ) : (
                <div className="research-table-wrap">
                  <table className="research-table">
                    <thead>
                      <tr>
                        <th>范围</th>
                        <th>行数</th>
                        <th>状态</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.exports.slice(0, 8).map((item) => (
                        <tr key={item.export_key}>
                          <td>
                            <b>{item.start_date} → {item.end_date}</b>
                            <small>{item.export_key}</small>
                          </td>
                          <td>{item.row_count}</td>
                          <td>
                            <span className="quality-tag pass">{item.status}</span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>

            <section className="panel findings-panel">
              <header className="panel-head">
                <div>
                  <p className="eyebrow">EVIDENCE CARDS</p>
                  <h3>已发布发现</h3>
                </div>
                <span className="chip chip-quiet">descriptive only</span>
              </header>
              {data.findings.published.length === 0 ? (
                <p className="empty-note">R0 不发布因果结论；证据卡保持草稿。</p>
              ) : (
                data.findings.published.map((finding) => (
                  <article key={finding.finding_key} className="finding-card">
                    <h4>{finding.title}</h4>
                    <p>{finding.conclusion}</p>
                    <footer>
                      <span>样本 {finding.sample_size}</span>
                      {finding.effect_size !== null ? <span>效应 {finding.effect_size}</span> : null}
                      <span>{formatWhen(finding.updated_at)}</span>
                    </footer>
                  </article>
                ))
              )}
            </section>
          </div>
        </>
      ) : null}
    </div>
  );
}
