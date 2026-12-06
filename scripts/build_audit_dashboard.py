#!/usr/bin/env python3
"""Build the self-contained audit dashboard and docs portal.

Reads docs/audit/findings.json + docs/health/health-snapshot.json and writes
docs/audit/project-audit.html and docs/index.html. No external assets or
network requests; the page embeds the latest snapshot and refreshes from
../health/health-snapshot.json when served over HTTP.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
FINDINGS = ROOT / "docs" / "audit" / "findings.json"
SNAPSHOT = ROOT / "docs" / "health" / "health-snapshot.json"
AUDIT_HTML = ROOT / "docs" / "audit" / "project-audit.html"
PORTAL_HTML = ROOT / "docs" / "index.html"
MANIFEST = ROOT / "MANIFEST.yaml"


def load_snapshot() -> dict:
    if SNAPSHOT.is_file():
        return json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    return {
        "generated_at": None,
        "score": None,
        "baseline_score": 37,
        "checks_score": None,
        "findings_score": None,
        "status": "not-run",
        "checks": [],
        "findings": {},
        "history": [{"generated_at": "2026-12-06T00:00:00Z", "score": 37, "status": "baseline"}],
    }


def load_manifest_summary() -> dict:
    if not MANIFEST.is_file():
        return {"total_files": 0, "total_bytes": 0}
    manifest = yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))
    return {
        "total_files": manifest["totals"]["total_files"],
        "total_bytes": manifest["totals"]["total_bytes"],
        "project_files": manifest["totals"]["project_files"],
    }


def data_payload() -> dict:
    findings = json.loads(FINDINGS.read_text(encoding="utf-8"))
    return {
        "snapshot": load_snapshot(),
        "findings": findings,
        "manifest": load_manifest_summary(),
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
    }


HTML_TEMPLATE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>LangLab 项目治理审计</title>
<style>
:root {
  --bg: #f3f5f7; --panel: #ffffff; --ink: #17222b; --muted: #5d6b76;
  --line: #dbe2e8; --accent: #0b6b5d; --accent-2: #0e4f6b;
  --p0: #b42318; --p1: #b54708; --p2: #33607a;
  --ok: #067647; --warn: #b54708; --fail: #b42318;
  --shadow: 0 1px 2px rgba(16, 24, 40, .05), 0 8px 24px rgba(16, 24, 40, .06);
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink); font: 14px/1.6 -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif; }
a { color: var(--accent-2); text-decoration: none; }
a:hover { text-decoration: underline; }
.wrap { max-width: 1180px; margin: 0 auto; padding: 28px 22px 64px; }
header.top { display: flex; flex-wrap: wrap; gap: 18px; align-items: flex-end; justify-content: space-between; padding: 20px 0 22px; border-bottom: 1px solid var(--line); }
.kicker { letter-spacing: .14em; text-transform: uppercase; color: var(--accent); font-size: 11px; font-weight: 700; }
h1 { margin: 4px 0 4px; font-size: 30px; line-height: 1.2; letter-spacing: -.02em; }
.sub { color: var(--muted); margin: 0; }
.hero { display: grid; grid-template-columns: 1.1fr .9fr; gap: 18px; margin: 22px 0; }
.card { background: var(--panel); border: 1px solid var(--line); border-radius: 14px; box-shadow: var(--shadow); }
.score-card { display: grid; grid-template-columns: 190px 1fr; gap: 18px; padding: 22px; align-items: center; }
.gauge { width: 170px; height: 170px; border-radius: 50%; display: grid; place-items: center; background: conic-gradient(var(--accent) calc(var(--p) * 1%), #e7ecef 0); position: relative; }
.gauge::after { content: ""; position: absolute; inset: 14px; background: var(--panel); border-radius: 50%; }
.gauge .inner { position: relative; z-index: 1; text-align: center; }
.gauge .num { font-size: 46px; font-weight: 750; line-height: 1; letter-spacing: -.03em; }
.gauge .den { color: var(--muted); font-size: 12px; }
.score-meta h2 { margin: 0 0 6px; font-size: 20px; }
.pills { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
.pill { display: inline-flex; gap: 6px; align-items: center; padding: 4px 10px; border-radius: 999px; font-size: 12px; font-weight: 650; background: #eef3f2; color: var(--accent); }
.pill.warn { background: #fdf0e4; color: var(--warn); }
.pill.fail { background: #fde8e6; color: var(--fail); }
.pill.muted { background: #eef1f3; color: var(--muted); }
.mini-grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 10px; margin-top: 16px; }
.mini { background: #f8fafb; border: 1px solid var(--line); border-radius: 10px; padding: 10px 12px; }
.mini .label { color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: .08em; }
.mini .value { font-size: 20px; font-weight: 700; margin-top: 2px; }
.side { padding: 20px; display: flex; flex-direction: column; gap: 14px; }
.side h3 { margin: 0; font-size: 14px; }
.trend svg { width: 100%; height: 120px; display: block; }
.legend { display: flex; gap: 12px; color: var(--muted); font-size: 11px; }
.sev-bars { display: grid; gap: 10px; }
.sev-row { display: grid; grid-template-columns: 54px 1fr 92px; gap: 10px; align-items: center; font-size: 12px; }
.bar { height: 8px; border-radius: 99px; background: #e7ecef; overflow: hidden; display: flex; }
.bar i { display: block; height: 100%; }
.bar .fixed { background: var(--ok); }
.bar .blocked { background: #d5a021; }
.bar .planned { background: #aab7c1; }
.section { margin-top: 26px; }
.section-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 10px; }
.section-head h2 { margin: 0; font-size: 18px; letter-spacing: -.01em; }
.section-head .note { color: var(--muted); font-size: 12px; }
.table-card { overflow: auto; }
table { width: 100%; border-collapse: collapse; min-width: 780px; }
th, td { text-align: left; padding: 10px 12px; border-bottom: 1px solid var(--line); vertical-align: top; }
th { background: #f8fafb; color: var(--muted); font-size: 11px; text-transform: uppercase; letter-spacing: .08em; position: sticky; top: 0; }
td { font-size: 13px; }
tr:last-child td { border-bottom: 0; }
.badge { display: inline-block; padding: 2px 7px; border-radius: 5px; font-size: 11px; font-weight: 700; letter-spacing: .02em; }
.badge.P0 { background: #fde8e6; color: var(--p0); }
.badge.P1 { background: #fdf0e4; color: var(--p1); }
.badge.P2 { background: #eaf1f6; color: var(--p2); }
.badge.fixed { background: #e7f6ee; color: var(--ok); }
.badge.blocked { background: #fdf3dc; color: #7a5200; }
.badge.planned { background: #eef1f3; color: var(--muted); }
.badge.pass { background: #e7f6ee; color: var(--ok); }
.badge.warn { background: #fdf0e4; color: var(--warn); }
.badge.fail { background: #fde8e6; color: var(--fail); }
.filters { display: flex; flex-wrap: wrap; gap: 6px; }
.filters button { border: 1px solid var(--line); background: var(--panel); color: var(--muted); padding: 5px 10px; border-radius: 999px; cursor: pointer; font: inherit; font-size: 12px; }
.filters button.active { background: var(--accent); border-color: var(--accent); color: #fff; }
.evidence { color: var(--muted); font-size: 12px; margin-top: 2px; }
.blocked-box { border-left: 3px solid #d5a021; background: #fffaf0; padding: 12px 14px; border-radius: 8px; margin-bottom: 10px; }
.blocked-box strong { display: block; margin-bottom: 2px; }
.command { background: #101820; color: #d7e2ea; padding: 12px 14px; border-radius: 10px; font: 12px/1.7 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; overflow: auto; }
.footer { margin-top: 34px; padding-top: 16px; border-top: 1px solid var(--line); color: var(--muted); font-size: 12px; display: flex; flex-wrap: wrap; gap: 12px; justify-content: space-between; }
.links { display: flex; flex-wrap: wrap; gap: 8px; }
.links a { border: 1px solid var(--line); background: var(--panel); border-radius: 8px; padding: 6px 10px; font-size: 12px; }
.empty { padding: 18px; color: var(--muted); }
@media (max-width: 900px) { .hero { grid-template-columns: 1fr; } .score-card { grid-template-columns: 1fr; justify-items: center; text-align: center; } .mini-grid { width: 100%; } }
@media print { body { background: #fff; } .card { box-shadow: none; } .filters { display: none; } }
</style>
</head>
<body>
<div class="wrap">
  <header class="top">
    <div>
      <div class="kicker">LangLab · Governance Audit</div>
      <h1>项目治理审计看板</h1>
      <p class="sub">大型长期团队项目基线 · 12 项可执行健康检查 · 问题闭环追踪</p>
    </div>
    <div class="sub" id="generated">等待快照…</div>
  </header>

  <div class="hero">
    <section class="card score-card">
      <div class="gauge" id="gauge"><div class="inner"><div class="num" id="score">—</div><div class="den">/ 100</div></div></div>
      <div class="score-meta">
        <h2 id="status-title">尚未运行健康检查</h2>
        <p class="sub" id="status-sub">运行 <code>make health</code> 生成快照与看板。</p>
        <div class="pills" id="status-pills"></div>
        <div class="mini-grid">
          <div class="mini"><div class="label">检查得分</div><div class="value" id="checks-score">—</div></div>
          <div class="mini"><div class="label">问题闭环</div><div class="value" id="findings-score">—</div></div>
          <div class="mini"><div class="label">基线</div><div class="value" id="baseline">37</div></div>
          <div class="mini"><div class="label">较基线</div><div class="value" id="delta">—</div></div>
        </div>
      </div>
    </section>

    <aside class="card side">
      <h3>健康分趋势 <span class="legend"><span>基线 → 最新</span></span></h3>
      <div class="trend" id="trend"></div>
      <h3>问题闭环（P0/P1/P2 加权）</h3>
      <div class="sev-bars" id="sev-bars"></div>
      <div class="legend" style="margin-top:auto"><span>■ fixed</span><span>■ blocked</span><span>■ planned</span></div>
    </aside>
  </div>

  <section class="section">
    <div class="section-head">
      <h2>12 项健康检查</h2>
      <span class="note" id="checks-note">权重合计 100；任一检查失败则整体失败</span>
    </div>
    <div class="card table-card">
      <table>
        <thead><tr><th>检查</th><th>权重</th><th>状态</th><th>证据 / 详情</th><th>耗时</th></tr></thead>
        <tbody id="checks-body"></tbody>
      </table>
      <div class="empty" id="checks-empty" hidden>尚未运行 <code>make health</code>。</div>
    </div>
  </section>

  <section class="section">
    <div class="section-head">
      <h2>问题清单</h2>
      <div class="filters" id="filters"></div>
    </div>
    <div class="card table-card">
      <table>
        <thead><tr><th>ID</th><th>等级</th><th>领域</th><th>问题</th><th>状态</th><th>负责人 / 验收</th></tr></thead>
        <tbody id="findings-body"></tbody>
      </table>
    </div>
  </section>

  <section class="section" id="blocked-section">
    <div class="section-head"><h2>Blocked 决策点</h2><span class="note">需要用户/法律顾问决策，不伪装成已修复</span></div>
    <div id="blocked-body"></div>
  </section>

  <section class="section">
    <div class="section-head"><h2>复核与入口</h2><span class="note">本地可复现，CI 运行同一脚本</span></div>
    <div class="command">make health   # 运行 12 项检查 + 写入 docs/health/health-snapshot.json + 刷新本看板
make verify   # 只跑数据库/迁移/种子数据校验
make test     # pytest（真实 PostgreSQL）
make ci       # migrate + seed + lint + test + health</div>
    <div class="links" style="margin-top:12px">
      <a href="2026-12-06-project-audit.md">审计报告</a>
      <a href="remediation-plan.md">整改计划</a>
      <a href="findings.json">findings.json</a>
      <a href="../health/health-snapshot.json">健康快照</a>
      <a href="../health/health-snapshot.md">健康摘要</a>
      <a href="../../file-ledger.html">文件台账</a>
      <a href="../data-architecture.md">数据架构</a>
    </div>
  </section>

  <div class="footer">
    <span id="footer-note">由 scripts/build_audit_dashboard.py 生成 · 无外部网络依赖</span>
    <span>数据源：findings.json + health-snapshot.json</span>
  </div>
</div>

<script type="application/json" id="payload">__DATA__</script>
<script>
const PAYLOAD = JSON.parse(document.getElementById('payload').textContent);
let SNAPSHOT = PAYLOAD.snapshot;
const FINDINGS = PAYLOAD.findings.findings;
const SEV_ORDER = {P0: 0, P1: 1, P2: 2};
const SEV_LABEL = {P0: 'P0 阻断', P1: 'P1 重要', P2: 'P2 计划'};
const STATUS_LABEL = {fixed: '已修复', blocked: 'Blocked', planned: '计划中', pass: '通过', warn: '警告', fail: '失败', 'not-run': '未运行'};
const esc = (value) => String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));

function statusClass(status) { return status === 'pass' ? 'fixed' : status === 'warn' ? 'blocked' : status === 'fail' ? 'fail' : 'planned'; }

function renderScore() {
  const score = SNAPSHOT.score;
  document.getElementById('generated').textContent = SNAPSHOT.generated_at ? `快照生成于 ${SNAPSHOT.generated_at}` : '尚未生成快照';
  document.getElementById('score').textContent = score === null || score === undefined ? '—' : score;
  document.getElementById('gauge').style.setProperty('--p', score || 0);
  document.getElementById('baseline').textContent = SNAPSHOT.baseline_score ?? 37;
  document.getElementById('checks-score').textContent = SNAPSHOT.checks_score ?? '—';
  document.getElementById('findings-score').textContent = SNAPSHOT.findings_score ?? '—';
  document.getElementById('delta').textContent = score === null || score === undefined ? '—' : `${score - (SNAPSHOT.baseline_score ?? 37) >= 0 ? '+' : ''}${score - (SNAPSHOT.baseline_score ?? 37)}`;
  const status = SNAPSHOT.status || 'not-run';
  document.getElementById('status-title').textContent = status === 'pass' ? '治理基线通过' : status === 'warn' ? '通过但有警告' : status === 'fail' ? '存在失败检查' : '尚未运行健康检查';
  document.getElementById('status-sub').textContent = status === 'pass' ? '12 项检查全部通过，P0/P1 已闭环或明确 blocked。' : status === 'warn' ? '失败项为 0，但存在需要关注的事项。' : status === 'fail' ? '请查看下方失败检查并修复后重跑 make health。' : '运行 make health 生成快照与看板。';
  const pills = document.getElementById('status-pills');
  pills.innerHTML = '';
  const add = (text, cls) => { const el = document.createElement('span'); el.className = `pill ${cls || ''}`; el.textContent = text; pills.appendChild(el); };
  add(`状态 ${STATUS_LABEL[status] || status}`, status === 'pass' ? '' : status === 'warn' ? 'warn' : status === 'fail' ? 'fail' : 'muted');
  if (SNAPSHOT.findings && SNAPSHOT.findings.counts_by_status) {
    add(`Fixed ${SNAPSHOT.findings.counts_by_status.fixed}`);
    add(`Blocked ${SNAPSHOT.findings.counts_by_status.blocked}`, 'warn');
    add(`Planned ${SNAPSHOT.findings.counts_by_status.planned}`, 'muted');
  }
}

function renderTrend() {
  const history = SNAPSHOT.history || [];
  const points = history.map((item, index) => ({x: 8 + index * (284 / Math.max(history.length - 1, 1)), y: 100 - (item.score / 100) * 84, score: item.score, at: item.generated_at}));
  if (!points.length) { document.getElementById('trend').innerHTML = '<div class="empty">暂无趋势</div>'; return; }
  const line = points.map((p, i) => `${i === 0 ? 'M' : 'L'}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ');
  const area = `${line} L${points[points.length - 1].x.toFixed(1)},104 L${points[0].x.toFixed(1)},104 Z`;
  const dots = points.map(p => `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="3.2" fill="#0b6b5d"><title>${esc(p.at || '')} · ${p.score}</title></circle>`).join('');
  document.getElementById('trend').innerHTML = `<svg viewBox="0 0 300 112" role="img" aria-label="健康分趋势">
    <defs><linearGradient id="fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0b6b5d" stop-opacity=".22"/><stop offset="1" stop-color="#0b6b5d" stop-opacity="0"/></linearGradient></defs>
    <path d="${area}" fill="url(#fill)"></path><path d="${line}" fill="none" stroke="#0b6b5d" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round"></path>${dots}
  </svg>`;
}

function renderSeverity() {
  const data = SNAPSHOT.findings;
  const container = document.getElementById('sev-bars');
  if (!data || !data.counts_by_severity) { container.innerHTML = '<div class="empty">暂无问题数据</div>'; return; }
  container.innerHTML = ['P0', 'P1', 'P2'].map(sev => {
    const total = data.counts_by_severity[sev] || 0;
    const fixed = (FINDINGS.filter(f => f.severity === sev && f.status === 'fixed').length / total) * 100;
    const blocked = (FINDINGS.filter(f => f.severity === sev && f.status === 'blocked').length / total) * 100;
    const planned = (FINDINGS.filter(f => f.severity === sev && f.status === 'planned').length / total) * 100;
    return `<div class="sev-row"><span class="badge ${sev}">${sev}</span><span class="bar"><i class="fixed" style="width:${fixed}%"></i><i class="blocked" style="width:${blocked}%"></i><i class="planned" style="width:${planned}%"></i></span><span class="evidence">${fixed.toFixed(0)}% fixed</span></div>`;
  }).join('');
}

function renderChecks() {
  const body = document.getElementById('checks-body');
  const checks = SNAPSHOT.checks || [];
  document.getElementById('checks-empty').hidden = checks.length > 0;
  body.innerHTML = checks.map(item => `<tr>
    <td><strong>${esc(item.title)}</strong><div class="evidence">${esc(item.id)}</div></td>
    <td>${item.weight}</td>
    <td><span class="badge ${statusClass(item.status)}">${esc(STATUS_LABEL[item.status] || item.status)}</span></td>
    <td>${esc(item.detail)}</td>
    <td class="evidence">${item.duration_ms ?? '—'} ms</td>
  </tr>`).join('');
  const failed = checks.filter(item => item.status === 'fail').length;
  const warned = checks.filter(item => item.status === 'warn').length;
  document.getElementById('checks-note').textContent = checks.length ? `${checks.length} 项检查 · ${failed} 失败 · ${warned} 警告 · 权重合计 ${checks.reduce((sum, item) => sum + item.weight, 0)}` : '尚未运行';
}

let activeFilter = {severity: 'all', status: 'all'};
function renderFindings() {
  const body = document.getElementById('findings-body');
  const rows = FINDINGS.filter(item => (activeFilter.severity === 'all' || item.severity === activeFilter.severity) && (activeFilter.status === 'all' || item.status === activeFilter.status))
    .sort((a, b) => SEV_ORDER[a.severity] - SEV_ORDER[b.severity] || a.id.localeCompare(b.id));
  body.innerHTML = rows.map(item => `<tr>
    <td><strong>${esc(item.id)}</strong></td>
    <td><span class="badge ${esc(item.severity)}">${esc(SEV_LABEL[item.severity] || item.severity)}</span></td>
    <td>${esc(item.domain)}</td>
    <td><strong>${esc(item.title)}</strong><div class="evidence">${esc(item.evidence)}</div></td>
    <td><span class="badge ${esc(item.status)}">${esc(STATUS_LABEL[item.status] || item.status)}</span></td>
    <td><div class="evidence">${esc(item.owner_role)}</div><div class="evidence">验收：${esc(item.acceptance)}</div></td>
  </tr>`).join('') || '<tr><td colspan="6" class="empty">没有匹配项</td></tr>';
}

function renderFilters() {
  const container = document.getElementById('filters');
  const options = [
    ['all', '全部'], ['P0', 'P0'], ['P1', 'P1'], ['P2', 'P2'],
    ['fixed', '已修复'], ['blocked', 'Blocked'], ['planned', '计划中']
  ];
  container.innerHTML = '';
  options.forEach(([value, label]) => {
    const button = document.createElement('button');
    button.textContent = label;
    const active = (['P0','P1','P2'].includes(value) && activeFilter.severity === value) || (!['P0','P1','P2'].includes(value) && activeFilter.status === value) || (value === 'all' && activeFilter.severity === 'all' && activeFilter.status === 'all');
    button.className = active ? 'active' : '';
    button.onclick = () => {
      if (['P0','P1','P2'].includes(value)) { activeFilter.severity = activeFilter.severity === value ? 'all' : value; }
      else if (value === 'all') { activeFilter = {severity: 'all', status: 'all'}; }
      else { activeFilter.status = activeFilter.status === value ? 'all' : value; }
      renderFilters(); renderFindings();
    };
    container.appendChild(button);
  });
}

function renderBlocked() {
  const blocked = FINDINGS.filter(item => item.status === 'blocked');
  document.getElementById('blocked-section').hidden = blocked.length === 0;
  document.getElementById('blocked-body').innerHTML = blocked.map(item => `<div class="blocked-box">
    <strong>${esc(item.id)} · ${esc(item.title)}</strong>
    <div class="evidence">${esc(item.blocked_reason)}</div>
    <div class="evidence" style="margin-top:4px">决策点：${esc(item.acceptance)}</div>
  </div>`).join('');
}

function renderAll() {
  renderScore(); renderTrend(); renderSeverity(); renderChecks(); renderFilters(); renderFindings(); renderBlocked();
  document.getElementById('footer-note').textContent = `由 scripts/build_audit_dashboard.py 生成 · 页面数据 ${PAYLOAD.generated_at} · 无外部网络依赖`;
}

async function refreshFromServer() {
  if (location.protocol === 'file:') return;
  try {
    const response = await fetch('../health/health-snapshot.json', {cache: 'no-store'});
    if (!response.ok) return;
    SNAPSHOT = await response.json();
    renderAll();
  } catch (error) { /* keep embedded snapshot */ }
}

renderAll();
if (location.protocol !== 'file:') setInterval(refreshFromServer, 15000);
</script>
</body>
</html>
"""


def build_audit_html(payload: dict) -> str:
    encoded = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    return HTML_TEMPLATE.replace("__DATA__", encoded)


PORTAL_TEMPLATE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>LangLab 文档与看板</title>
<style>
:root { --bg:#f3f5f7; --panel:#fff; --ink:#17222b; --muted:#5d6b76; --line:#dbe2e8; --accent:#0b6b5d; --accent2:#0e4f6b; }
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--ink); font:14px/1.6 -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif; }
.wrap { max-width:1100px; margin:0 auto; padding:34px 22px 60px; }
.kicker { letter-spacing:.14em; text-transform:uppercase; color:var(--accent); font-size:11px; font-weight:700; }
h1 { font-size:34px; margin:6px 0 4px; letter-spacing:-.03em; }
.sub { color:var(--muted); margin:0 0 24px; }
.grid { display:grid; grid-template-columns:repeat(3,1fr); gap:14px; }
.card { display:block; background:var(--panel); border:1px solid var(--line); border-radius:14px; padding:18px; color:inherit; text-decoration:none; box-shadow:0 1px 2px rgba(16,24,40,.04); transition:transform .12s ease, box-shadow .12s ease; }
.card:hover { transform:translateY(-2px); box-shadow:0 8px 24px rgba(16,24,40,.08); text-decoration:none; }
.card h2 { margin:0 0 6px; font-size:16px; }
.card p { margin:0; color:var(--muted); font-size:12px; }
.card .metric { margin-top:14px; font-size:24px; font-weight:750; color:var(--accent); }
.card .metric small { font-size:11px; color:var(--muted); font-weight:500; }
.wide { grid-column:span 2; }
.footer { margin-top:28px; padding-top:16px; border-top:1px solid var(--line); color:var(--muted); font-size:12px; }
code { background:#eef1f3; padding:1px 5px; border-radius:4px; }
@media (max-width:850px) { .grid { grid-template-columns:1fr; } .wide { grid-column:span 1; } }
</style>
</head>
<body>
<div class="wrap">
  <div class="kicker">LangLab · Docs Portal</div>
  <h1>文档与可执行入口</h1>
  <p class="sub">一个起点访问审计看板、健康快照、文件台账、ERD、数据控制台和项目文档。</p>
  <div class="grid">
    <a class="card wide" href="audit/project-audit.html">
      <h2>治理审计看板</h2>
      <p>健康分、12 项检查、P0/P1/P2 问题闭环、Blocked 决策点与趋势。</p>
      <div class="metric" id="score">—<small> / 100</small></div>
    </a>
    <a class="card" href="health/health-snapshot.md">
      <h2>健康快照</h2>
      <p>最新一次 <code>make health</code> 的可读摘要与机器快照。</p>
      <div class="metric" id="checks">—<small> 项检查</small></div>
    </a>
    <a class="card" href="../file-ledger.html">
      <h2>文件台账</h2>
      <p>全部登记文件的大小、MD5、来源、派生关系和生命周期。</p>
      <div class="metric">__FILES__<small> 个登记文件</small></div>
    </a>
    <a class="card" href="erd.html">
      <h2>数据模型 ERD</h2>
      <p>30 张表、外键、约束与索引的可视化关系图。</p>
      <div class="metric">30<small> 张表 · 2 视图</small></div>
    </a>
    <a class="card" href="data-console.html">
      <h2>数据控制台</h2>
      <p>Segment 01 的语料、词汇、媒体资产与质量检查视图。</p>
      <div class="metric">66<small> cues · 701 words</small></div>
    </a>
    <a class="card" href="audit/2026-12-06-project-audit.md">
      <h2>审计报告</h2>
      <p>十大领域逐项证据、36 项发现、评分方法与限制。</p>
      <div class="metric">36<small> 项发现</small></div>
    </a>
    <a class="card" href="audit/remediation-plan.md">
      <h2>整改计划</h2>
      <p>P0/P1/P2 状态、责任人、依赖、验收标准与验证门。</p>
      <div class="metric">24<small> fixed · 2 blocked</small></div>
    </a>
    <a class="card" href="../README.md">
      <h2>项目 README</h2>
      <p>快速开始、目录结构、命令、数据基线与已知限制。</p>
      <div class="metric">v0.1<small> 内部阶段</small></div>
    </a>
    <a class="card" href="index.md">
      <h2>文档地图</h2>
      <p>按角色与任务组织的文档入口，以及单一事实来源说明。</p>
      <div class="metric">Docs<small> index</small></div>
    </a>
  </div>
  <div class="footer">由 <code>scripts/build_audit_dashboard.py</code> 生成 · 无外部网络依赖 · 运行 <code>make health</code> 刷新数据</div>
</div>
<script type="application/json" id="payload">__DATA__</script>
<script>
const data = JSON.parse(document.getElementById('payload').textContent);
const score = data.snapshot.score;
document.getElementById('score').innerHTML = `${score ?? '—'}<small> / 100</small>`;
document.getElementById('checks').innerHTML = `${(data.snapshot.checks || []).length || '—'}<small> 项检查</small>`;
</script>
</body>
</html>
"""


def build_portal(payload: dict) -> str:
    encoded = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    html = PORTAL_TEMPLATE.replace("__DATA__", encoded)
    return html.replace("__FILES__", str(payload["manifest"].get("total_files", 0)))


def main() -> int:
    payload = data_payload()
    AUDIT_HTML.write_text(build_audit_html(payload), encoding="utf-8")
    PORTAL_HTML.write_text(build_portal(payload), encoding="utf-8")
    print(f"wrote {AUDIT_HTML.relative_to(ROOT)} ({AUDIT_HTML.stat().st_size:,} bytes)")
    print(f"wrote {PORTAL_HTML.relative_to(ROOT)} ({PORTAL_HTML.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
