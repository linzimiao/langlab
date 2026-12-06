#!/usr/bin/env python3
"""Build the self-contained quality evidence dashboard and docs portal.

Reads docs/audit/findings.json + docs/health/health-snapshot.json and writes
docs/audit/project-audit.html and docs/index.html. No external assets or
network requests; the page embeds the latest snapshot and refreshes from
../health/health-snapshot.json when served over HTTP.

The dashboard deliberately has no single health score: Gate, Quality
Confidence, Production Evidence and Known Blind Spots are separate conclusions.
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
        "schema": "langlab-health/v2",
        "generated_at": None,
        "gate": {"status": "FAIL", "passed": 0, "total": 0, "failed": []},
        "confidence": {"score": 0, "level": "None", "raw": 0, "cap": 0, "caps": [], "dimensions": []},
        "production_evidence": {"status": "NONE", "e4_count": 0, "items": []},
        "blind_spots": [],
        "quality_attributes": [],
        "evidence": {},
        "findings": {},
        "checks": [],
        "history": [],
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
<title>LangLab 质量证据看板</title>
<style>
:root {
  --bg:#f2f5f7; --panel:#fff; --ink:#15222c; --muted:#5c6b77;
  --line:#dbe3e8; --accent:#0b6b5d; --accent2:#1f5f8b;
  --ok:#067647; --warn:#b54708; --fail:#b42318; --info:#33607a;
  --e0:#8a97a3; --e1:#b54708; --e2:#1f5f8b; --e3:#0b6b5d; --e4:#067647;
  --shadow:0 1px 2px rgba(16,24,40,.05),0 8px 24px rgba(16,24,40,.06);
}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif}
a{color:var(--accent2);text-decoration:none}a:hover{text-decoration:underline}
code{background:#eef2f4;padding:1px 5px;border-radius:4px;font:12px ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.wrap{max-width:1240px;margin:0 auto;padding:26px 22px 64px}
header.top{display:flex;flex-wrap:wrap;gap:18px;align-items:flex-end;justify-content:space-between;padding:18px 0 20px;border-bottom:1px solid var(--line)}
.kicker{letter-spacing:.14em;text-transform:uppercase;color:var(--accent);font-size:11px;font-weight:700}
h1{margin:4px 0;font-size:30px;line-height:1.2;letter-spacing:-.02em}
.sub{color:var(--muted);margin:0}
.top-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:22px 0}
.card{background:var(--panel);border:1px solid var(--line);border-radius:14px;box-shadow:var(--shadow)}
.kpi{padding:18px;min-height:190px;display:flex;flex-direction:column;gap:8px}
.kpi .label{font-size:11px;letter-spacing:.09em;text-transform:uppercase;color:var(--muted);font-weight:700}
.kpi .big{font-size:44px;line-height:1;font-weight:780;letter-spacing:-.04em}
.kpi .big small{font-size:13px;color:var(--muted);font-weight:600;letter-spacing:0}
.kpi .desc{color:var(--muted);font-size:12px}
.kpi.gate-pass{border-top:4px solid var(--ok)}.kpi.gate-fail{border-top:4px solid var(--fail)}
.kpi.conf{border-top:4px solid var(--accent2)}.kpi.prod{border-top:4px solid var(--warn)}.kpi.blind{border-top:4px solid var(--e0)}
.pill{display:inline-flex;align-items:center;gap:5px;padding:3px 9px;border-radius:999px;font-size:11px;font-weight:700;background:#eef3f2;color:var(--accent)}
.pill.ok{background:#e7f6ee;color:var(--ok)}.pill.warn{background:#fdf0e4;color:var(--warn)}.pill.fail{background:#fde8e6;color:var(--fail)}.pill.muted{background:#eef1f3;color:var(--muted)}.pill.blue{background:#eaf1f6;color:var(--info)}
.dim{display:grid;grid-template-columns:1fr 34px;gap:4px 8px;align-items:center;font-size:11px;margin-top:6px}
.dim span{color:var(--muted)}.dim b{text-align:right}.dim i{grid-column:1/3;height:6px;border-radius:99px;background:#e7ecef;overflow:hidden;display:block}.dim em{display:block;height:100%;background:var(--accent2)}
.dim small{grid-column:1/3;color:var(--muted);font-size:10px}
.fail-list{margin:0;padding-left:16px;color:var(--fail);font-size:12px}
.section{margin-top:26px}
.section-head{display:flex;flex-wrap:wrap;align-items:baseline;justify-content:space-between;gap:8px;margin-bottom:10px}
.section-head h2{margin:0;font-size:18px;letter-spacing:-.01em}
.section-head .note{color:var(--muted);font-size:12px}
.panel{padding:18px}
.layer-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}
.layer{padding:14px 16px;border-radius:12px;border:1px solid var(--line);background:var(--panel)}
.layer h3{margin:0 0 4px;font-size:14px}.layer .q{color:var(--muted);font-size:11px;min-height:30px}
.layer .status{font-weight:750;font-size:15px;margin-top:6px}
.layer .meta{color:var(--muted);font-size:11px;margin-top:2px}
.attr-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}
.attr{border:1px solid var(--line);border-radius:12px;padding:12px 14px;background:var(--panel)}
.attr h3{margin:0 0 4px;font-size:13px}
.attr .counts{color:var(--muted);font-size:11px}
.badge{display:inline-block;padding:2px 7px;border-radius:5px;font-size:11px;font-weight:700;letter-spacing:.02em}
.badge.ok,.badge.pass,.badge.verified,.badge.fixed{background:#e7f6ee;color:var(--ok)}
.badge.warn,.badge.partial,.badge.blocked{background:#fdf0e4;color:var(--warn)}
.badge.fail{background:#fde8e6;color:var(--fail)}
.badge.muted,.badge.not_verifiable,.badge.planned{background:#eef1f3;color:var(--muted)}
.badge.P0{background:#fde8e6;color:var(--fail)}.badge.P1{background:#fdf0e4;color:var(--warn)}.badge.P2{background:#eaf1f6;color:var(--info)}
.badge.E0{background:#eef1f3;color:var(--e0)}.badge.E1{background:#fdf0e4;color:var(--e1)}.badge.E2{background:#eaf1f6;color:var(--e2)}.badge.E3{background:#e7f6ee;color:var(--e3)}.badge.E4{background:#dff3e8;color:var(--e4)}
.two{display:grid;grid-template-columns:1.15fr .85fr;gap:14px}
.three{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}
.metric-card{border:1px solid var(--line);border-radius:12px;padding:14px;background:var(--panel)}
.metric-card .label{color:var(--muted);font-size:11px;text-transform:uppercase;letter-spacing:.08em}
.metric-card .value{font-size:24px;font-weight:760;margin-top:2px}.metric-card .value small{font-size:11px;color:var(--muted);font-weight:500}
.metric-card .desc{color:var(--muted);font-size:11px;margin-top:4px}
.bar{height:9px;border-radius:99px;background:#e7ecef;position:relative;overflow:hidden;margin:10px 0 6px}
.bar em{display:block;height:100%;background:linear-gradient(90deg,var(--accent2),var(--accent))}
.bar .threshold,.bar .target{position:absolute;top:-3px;bottom:-3px;width:2px;background:#b42318}.bar .target{background:var(--ok)}
.bar-legend{display:flex;gap:14px;color:var(--muted);font-size:11px}
table{width:100%;border-collapse:collapse;min-width:720px}
th,td{text-align:left;padding:9px 11px;border-bottom:1px solid var(--line);vertical-align:top}
th{background:#f8fafb;color:var(--muted);font-size:11px;text-transform:uppercase;letter-spacing:.08em;position:sticky;top:0}
td{font-size:12.5px}tr:last-child td{border-bottom:0}
.table-card{overflow:auto;border:1px solid var(--line);border-radius:12px;background:var(--panel)}
.empty{padding:16px;color:var(--muted);font-size:12px}
.note-box{border-left:3px solid var(--warn);background:#fffaf0;padding:12px 14px;border-radius:8px;color:#6b4a00;font-size:12px;margin-top:10px}
.info-box{border-left:3px solid var(--accent2);background:#f2f7fa;padding:12px 14px;border-radius:8px;font-size:12px;margin-top:10px}
.survivors{display:flex;flex-wrap:wrap;gap:5px;margin-top:8px}
.survivors code{font-size:10px;background:#fde8e6;color:#8a1c13;padding:2px 5px}
.filters{display:flex;flex-wrap:wrap;gap:6px}
.filters button{border:1px solid var(--line);background:var(--panel);color:var(--muted);padding:5px 10px;border-radius:999px;cursor:pointer;font:inherit;font-size:12px}
.filters button.active{background:var(--accent);border-color:var(--accent);color:#fff}
.blocked-box{border-left:3px solid #d5a021;background:#fffaf0;padding:12px 14px;border-radius:8px;margin-bottom:10px}
.blocked-box strong{display:block;margin-bottom:2px}
.command{background:#101820;color:#d7e2ea;padding:12px 14px;border-radius:10px;font:12px/1.7 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;overflow:auto}
.links{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}
.links a{border:1px solid var(--line);background:var(--panel);border-radius:8px;padding:6px 10px;font-size:12px}
.footer{margin-top:34px;padding-top:16px;border-top:1px solid var(--line);color:var(--muted);font-size:12px;display:flex;flex-wrap:wrap;gap:12px;justify-content:space-between}
.trend svg{width:100%;height:150px;display:block}
.legend{display:flex;gap:14px;color:var(--muted);font-size:11px;margin-top:6px}
@media(max-width:1050px){.top-grid{grid-template-columns:repeat(2,1fr)}.layer-grid{grid-template-columns:repeat(2,1fr)}.attr-grid{grid-template-columns:repeat(2,1fr)}}
@media(max-width:720px){.top-grid,.layer-grid,.attr-grid,.two,.three{grid-template-columns:1fr}.wrap{padding:18px 14px 48px}}
@media print{body{background:#fff}.card{box-shadow:none}.filters{display:none}}
</style>
</head>
<body>
<div class="wrap">
  <header class="top">
    <div>
      <div class="kicker">LangLab · Quality Evidence</div>
      <h1>质量证据看板</h1>
      <p class="sub">Gate · Quality Confidence · Production Evidence · Known Blind Spots · 多层证据，不设单一总分</p>
    </div>
    <div class="sub" id="generated">等待快照…</div>
  </header>

  <div class="top-grid">
    <section class="card kpi" id="gate-card">
      <div class="label">L0 Gate · 放行结论</div>
      <div class="big" id="gate-status">—</div>
      <div class="desc" id="gate-desc">运行 make health 生成结论</div>
      <div id="gate-pills"></div>
      <ul class="fail-list" id="gate-fails"></ul>
    </section>
    <section class="card kpi conf">
      <div class="label">Quality Confidence · 证据置信度</div>
      <div class="big" id="conf-score">—<small> /100</small></div>
      <div class="desc" id="conf-desc">这不是产品质量分，而是“证据够不够支撑判断”。</div>
      <div id="conf-pills"></div>
      <div id="conf-dims"></div>
    </section>
    <section class="card kpi prod">
      <div class="label">Production Evidence · 真实世界</div>
      <div class="big" id="prod-status">—</div>
      <div class="desc" id="prod-desc">生产部署 / 真实用户 / SLO / 学习效果</div>
      <div id="prod-items"></div>
    </section>
    <section class="card kpi blind">
      <div class="label">Known Blind Spots · 显式未知</div>
      <div class="big" id="blind-count">—</div>
      <div class="desc" id="blind-desc">未知不扣分，但限制置信度并必须有关闭计划。</div>
      <div id="blind-top"></div>
    </section>
  </div>

  <section class="section">
    <div class="section-head"><h2>六层证据</h2><span class="note">L0 放行 → L1 行为 → L2 质量属性 → L3 运行 → L4 产品 → L5 对抗/独立</span></div>
    <div class="layer-grid" id="layers"></div>
  </section>

  <section class="section">
    <div class="section-head"><h2>ISO/IEC 25010 质量属性</h2><span class="note">Verified / Partial / Not verifiable；本地 E2 不等于生产</span></div>
    <div class="attr-grid" id="attributes"></div>
  </section>

  <section class="section">
    <div class="section-head"><h2>测试有效性：变异优先，覆盖率仅参考</h2><span class="note">门槛 60% · 目标 75% · 幸存变异体公开</span></div>
    <div class="two">
      <div class="card panel">
        <div class="three">
          <div class="metric-card"><div class="label">Mutation score</div><div class="value" id="mut-score">—<small>%</small></div><div class="desc" id="mut-threshold">threshold —</div></div>
          <div class="metric-card"><div class="label">Killed / Survived</div><div class="value" id="mut-killed">—</div><div class="desc" id="mut-timeout">timeouts —</div></div>
          <div class="metric-card"><div class="label">Line coverage（参考）</div><div class="value" id="cov-percent">—<small>%</small></div><div class="desc">不得单独作为结论</div></div>
        </div>
        <div class="bar" id="mut-bar"><em id="mut-fill" style="width:0"></em><span class="threshold" style="left:60%"></span><span class="target" style="left:75%"></span></div>
        <div class="bar-legend"><span>0</span><span>门槛 60</span><span>目标 75</span><span>100</span></div>
        <div class="desc" style="margin-top:8px" id="mut-source">核心模块：api/security.py + db/seed_core.py</div>
        <div class="survivors" id="mut-survivors"></div>
      </div>
      <div class="card panel">
        <h3 style="margin:0 0 8px;font-size:14px">行为测试套件</h3>
        <div class="table-card"><table><thead><tr><th>Suite</th><th>Tests</th><th>Fail</th><th>Skip</th></tr></thead><tbody id="suite-body"></tbody></table></div>
        <div class="desc" style="margin-top:8px" id="hypothesis-note">Hypothesis max_examples —</div>
      </div>
    </div>
  </section>

  <section class="section">
    <div class="section-head"><h2>安全与供应链</h2><span class="note">密钥、漏洞、注入、许可证；认证/授权缺口单独标注</span></div>
    <div class="three" id="security-cards"></div>
    <div class="note-box" id="authz-note"></div>
  </section>

  <section class="section">
    <div class="section-head"><h2>运行、性能与恢复</h2><span class="note">本地 p50/p95 与恢复演练；没有生产 SLO</span></div>
    <div class="card panel">
      <div class="table-card"><table><thead><tr><th>Endpoint</th><th>Samples</th><th>p50</th><th>p95</th><th>Max</th><th>Throughput</th><th>Budget p95</th><th>Status</th></tr></thead><tbody id="perf-body"></tbody></table></div>
      <div class="info-box" id="slo-note">SLO readiness：只有本地预算，没有生产 SLI / 错误预算 / on-call。</div>
    </div>
    <div class="three" style="margin-top:12px" id="backup-cards"></div>
  </section>

  <section class="section">
    <div class="section-head"><h2>DORA 代理指标</h2><span class="note">无生产部署时全部 N/A；不用本地 commit 数冒充</span></div>
    <div class="attr-grid" id="dora"></div>
  </section>

  <section class="section">
    <div class="section-head"><h2>产品与学习</h2><span class="note">L4 当前为 NONE；这是最重要的未验证区域</span></div>
    <div class="card panel" id="product-panel"></div>
  </section>

  <section class="section">
    <div class="section-head"><h2>盲区清单</h2><span class="note">每条都有风险、关闭计划、负责人角色</span></div>
    <div class="table-card"><table><thead><tr><th>ID</th><th>领域</th><th>证据</th><th>风险</th><th>关闭计划</th><th>负责人</th></tr></thead><tbody id="blind-body"></tbody></table></div>
  </section>

  <section class="section">
    <div class="section-head"><h2>证据台账</h2><span class="note">每个结论都可追溯到 JSON / 命令；独立复核会复算</span></div>
    <div class="table-card"><table><thead><tr><th>Evidence</th><th>Status</th><th>Value</th></tr></thead><tbody id="evidence-body"></tbody></table></div>
  </section>

  <section class="section">
    <div class="section-head"><h2>Gate 检查</h2><span class="note">二值放行；异常/无法执行按失败处理</span></div>
    <div class="table-card"><table><thead><tr><th>检查</th><th>层</th><th>Gate</th><th>状态</th><th>证据 / 详情</th><th>耗时</th></tr></thead><tbody id="checks-body"></tbody></table></div>
  </section>

  <section class="section">
    <div class="section-head"><h2>置信度趋势</h2><span class="note">只画证据置信度，不画单一评分</span></div>
    <div class="card panel"><div class="trend" id="trend"></div><div class="legend"><span>● 绿=Gate PASS</span><span>● 红=Gate FAIL</span><span>虚线=60 参考线</span></div></div>
  </section>

  <section class="section">
    <div class="section-head"><h2>问题清单</h2><div class="filters" id="filters"></div></div>
    <div class="table-card"><table><thead><tr><th>ID</th><th>等级</th><th>领域</th><th>问题</th><th>状态</th><th>负责人 / 验收</th></tr></thead><tbody id="findings-body"></tbody></table></div>
  </section>

  <section class="section" id="blocked-section">
    <div class="section-head"><h2>Blocked 决策点</h2><span class="note">需要用户/法务决策，不伪装成已修复</span></div>
    <div id="blocked-body"></div>
  </section>

  <section class="section">
    <div class="section-head"><h2>命令与入口</h2><span class="note">本地可复现，CI 运行同一 healthcheck</span></div>
    <div class="command">make health       # 复用新鲜变异报告 + Gate/证据 + 快照 + 看板
make health-full  # 强制重跑变异测试 + 全部证据
make mutation     # 核心模块变异测试
make check-checker# 注入缺陷，验证检查会失败
make review       # 脚本化独立复核（复算 + 抽样）
make performance  # 本地 p50/p95/吞吐
make backup-verify# dump/restore + 行数/校验和对比</div>
    <div class="links">
      <a href="../quality/health-framework-v2.md">健康框架 v2</a>
      <a href="../quality/metrics-catalog.md">指标目录</a>
      <a href="../quality/quality-attribute-scenarios.md">质量属性场景</a>
      <a href="../quality/blind-spots.md">盲区清单</a>
      <a href="../health/health-snapshot.json">健康快照</a>
      <a href="../health/health-snapshot.md">人读摘要</a>
      <a href="2026-12-06-project-audit.md">审计报告</a>
      <a href="remediation-plan.md">整改计划</a>
      <a href="findings.json">findings.json</a>
      <a href="../../file-ledger.html">文件台账</a>
    </div>
  </section>

  <div class="footer">
    <span id="footer-note">由 scripts/build_audit_dashboard.py 生成 · 无外部网络依赖</span>
    <span>数据源：health-snapshot.json + findings.json · 不提供单一总分</span>
  </div>
</div>

<script type="application/json" id="payload">__DATA__</script>
<script>
const PAYLOAD = JSON.parse(document.getElementById('payload').textContent);
let S = PAYLOAD.snapshot || {};
const FINDINGS = (PAYLOAD.findings && PAYLOAD.findings.findings) || [];
const SEV_ORDER = {P0:0,P1:1,P2:2};
const SEV_LABEL = {P0:'P0 阻断',P1:'P1 重要',P2:'P2 计划'};
const STATUS_LABEL = {pass:'通过',warn:'警告',fail:'失败',fixed:'已修复',blocked:'Blocked',planned:'计划中',verified:'Verified',partial:'Partial',not_verifiable:'Not verifiable',none:'NONE'};
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const E = () => S.evidence || {};
const pct = v => (v === null || v === undefined) ? '—' : `${v}%`;
const badge = (status, text) => `<span class="badge ${esc(status)}">${esc(text || STATUS_LABEL[status] || status)}</span>`;
const levelBadge = level => `<span class="badge ${esc(level || 'E0')}">${esc(level || 'E0')}</span>`;
const statusClass = s => s === 'pass' || s === 'verified' ? 'ok' : s === 'fail' ? 'fail' : s === 'warn' || s === 'partial' ? 'warn' : 'muted';

function set(id, html){ const el = document.getElementById(id); if(el) el.innerHTML = html; }

function renderTop(){
  const gate = S.gate || {};
  const conf = S.confidence || {};
  const prod = S.production_evidence || {};
  const blind = S.blind_spots || [];
  document.getElementById('generated').textContent = S.generated_at ? `快照生成于 ${S.generated_at}` : '尚未生成快照';
  document.getElementById('gate-card').className = `card kpi ${gate.status === 'PASS' ? 'gate-pass' : 'gate-fail'}`;
  document.getElementById('gate-status').textContent = gate.status || '—';
  document.getElementById('gate-desc').textContent = gate.total ? `${gate.passed}/${gate.total} 项 Gate 检查通过` : '运行 make health 生成结论';
  set('gate-pills', `<span class="pill ${gate.status === 'PASS' ? 'ok' : 'fail'}">${gate.status === 'PASS' ? '可继续' : '停止放行'}</span> <span class="pill muted">二值，不做平均</span>`);
  const failed = gate.failed || [];
  set('gate-fails', failed.map(f => `<li><strong>${esc(f.id)}</strong> ${esc(f.detail)}</li>`).join(''));
  document.getElementById('gate-fails').style.display = failed.length ? 'block' : 'none';

  document.getElementById('conf-score').innerHTML = `${conf.score ?? '—'}<small> /100</small>`;
  document.getElementById('conf-desc').textContent = conf.note || '这不是产品质量分，而是“证据够不够支撑判断”。';
  set('conf-pills', `<span class="pill ${conf.level === 'High' ? 'ok' : conf.level === 'Low' ? 'warn' : 'blue'}">${esc(conf.level || '—')}</span> <span class="pill muted">raw ${conf.raw ?? '—'} · cap ${conf.cap ?? '—'}</span>`);
  set('conf-dims', (conf.dimensions || []).map(d => `<div class="dim"><span>${esc(d.name)} · w${Math.round((d.weight || 0) * 100)}%</span><b>${d.score}</b><i><em style="width:${d.score}%"></em></i><small>${esc(d.evidence_level)} · ${esc(d.reason)}</small></div>`).join(''));

  document.getElementById('prod-status').textContent = prod.status || '—';
  document.getElementById('prod-desc').textContent = `E4 = ${prod.e4_count ?? 0} · 本地/CI 证据不算生产证据`;
  set('prod-items', (prod.items || []).slice(0, 3).map(i => `<div class="desc">${levelBadge(i.level)} ${esc(i.name)}</div>`).join(''));

  document.getElementById('blind-count').textContent = blind.length || 0;
  const counts = {E0:0,E1:0,E2:0,E3:0,E4:0};
  blind.forEach(b => { counts[b.evidence_level] = (counts[b.evidence_level] || 0) + 1; });
  document.getElementById('blind-desc').textContent = `E0 ${counts.E0} · E1 ${counts.E1} · E2 ${counts.E2} · 全部附带关闭计划`;
  set('blind-top', blind.slice(0, 3).map(b => `<div class="desc">${levelBadge(b.evidence_level)} ${esc(b.area)}</div>`).join(''));
}

function renderLayers(){
  const gate = S.gate || {}, ev = E(), conf = S.confidence || {};
  const tests = ev.tests || {}, mut = ev.mutation || {}, perf = ev.performance || {}, backup = ev.backup_restore || {};
  const checker = ev.check_the_checker || {}, review = ev.independent_review || {};
  const layers = [
    {id:'L0', name:'Gate 放行', q:'现在能不能合并/发布？', status:gate.status || '—', cls:gate.status === 'PASS' ? 'ok' : 'fail', meta:`${gate.passed || 0}/${gate.total || 0} 项`},
    {id:'L1', name:'行为', q:'不变量、契约、故障是否成立？', status:(ev.behavior && ev.behavior.status) || '—', cls:statusClass(ev.behavior && ev.behavior.status), meta:`tests ${tests.total ?? '—'} · mutation ${mut.score ?? '—'}%`},
    {id:'L2', name:'质量属性', q:'性能、安全、恢复是否达标？', status:perf.status === 'pass' && backup.status === 'pass' ? 'verified' : 'partial', cls:'warn', meta:`p95 ${perf.endpoints ? Math.max(...perf.endpoints.map(e => e.p95_ms)).toFixed(1) : '—'} ms · restore ${backup.rto_seconds ?? '—'}s`},
    {id:'L3', name:'运行/交付', q:'能否运营、观测、发布？', status:'local-only', cls:'warn', meta:'CI/容器/手册存在；无生产 SLO/DORA'},
    {id:'L4', name:'产品/学习', q:'真实用户是否受益？', status:'NONE', cls:'muted', meta:'无真实用户/留存/学习增益'},
    {id:'L5', name:'对抗/独立', q:'我们的判断本身可信吗？', status:(checker.status === 'pass' && review.status === 'pass') ? 'pass' : 'fail', cls:(checker.status === 'pass' && review.status === 'pass') ? 'ok' : 'fail', meta:`checker ${checker.detected ?? '—'}/${checker.injected ?? '—'} · review ${review.checks ?? '—'} checks`}
  ];
  set('layers', layers.map(l => `<div class="layer"><h3>${l.id} · ${esc(l.name)}</h3><div class="q">${esc(l.q)}</div><div class="status">${badge(l.cls === 'ok' ? 'ok' : l.cls, l.status)}</div><div class="meta">${esc(l.meta)}</div></div>`).join(''));
}

function renderAttributes(){
  const rows = S.quality_attributes || [];
  set('attributes', rows.map(a => `<div class="attr"><h3>${esc(a.name)}</h3>${badge(a.status)}<div class="counts">Verified ${a.verified} · Partial ${a.partial} · Not verifiable ${a.not_verifiable}</div></div>`).join('') || '<div class="empty">暂无场景数据</div>');
}

function renderTests(){
  const mut = E().mutation || {}, cov = (E().tests || {}).coverage || {}, tests = E().tests || {};
  document.getElementById('mut-score').innerHTML = `${mut.score ?? '—'}<small>%</small>`;
  document.getElementById('mut-threshold').textContent = `门槛 ${mut.threshold ?? 60}% · 目标 ${mut.target ?? 75}% · ${mut.stale ? 'STALE' : 'fresh'}`;
  document.getElementById('mut-killed').textContent = `${mut.killed ?? '—'} / ${mut.survived ?? '—'}`;
  document.getElementById('mut-timeout').textContent = `timeout ${mut.timeout ?? 0}`;
  document.getElementById('cov-percent').innerHTML = `${cov.percent ?? '—'}<small>%</small>`;
  document.getElementById('mut-fill').style.width = `${Math.max(0, Math.min(100, mut.score || 0))}%`;
  set('mut-survivors', (mut.survivors_sample || []).slice(0, 8).map(s => `<code>${esc(s)}</code>`).join('') || '<span class="desc">无幸存样本</span>');
  document.getElementById('mut-source').textContent = `核心模块：api/security.py + db/seed_core.py · 超时/等价变异需人工分诊`;
  const suites = tests.suites || {};
  const wanted = ['test_properties','test_contract','test_fault_injection','test_seed_core'];
  set('suite-body', wanted.map(name => {
    const s = suites[name] || {total:0,failures:0,skipped:0};
    return `<tr><td><code>${name}</code></td><td>${s.total}</td><td>${s.failures || 0}</td><td>${s.skipped || 0}</td></tr>`;
  }).join(''));
  document.getElementById('hypothesis-note').textContent = `Hypothesis max_examples = ${tests.hypothesis_examples ?? '—'} · 总测试 ${tests.total ?? '—'} · 失败 ${tests.failures ?? '—'}`;
}

function renderSecurity(){
  const ev = E(), deps = ev.dependencies || {}, lic = ev.licenses || {}, sec = ev.security_headers || {}, behavior = ev.behavior || {};
  const vulns = (deps.vulnerabilities || []).length;
  const cards = [
    {label:'密钥扫描', value:ev.secrets ? ev.secrets.status : '—', desc:ev.secrets ? ev.secrets.detail : 'no data'},
    {label:'依赖漏洞', value:deps.status || '—', desc:`${deps.dependencies ?? '—'} deps · ${vulns} known`},
    {label:'安全响应头', value:sec.status || '—', desc:'nosniff / DENY / no-store / request-id'},
    {label:'故障注入', value:behavior.status || '—', desc:'DB down / bad JSON / 413 / 429 / SQLi / 404'},
    {label:'许可证未知', value:lic.unknown ?? '—', desc:`copyleft ${lic.copyleft ?? '—'} · 仅元数据，非法务结论`},
    {label:'认证/授权', value:'E0', desc:'P0-05 blocked；魔法链接/多用户隔离尚未实现'}
  ];
  set('security-cards', cards.map(c => `<div class="metric-card"><div class="label">${esc(c.label)}</div><div class="value">${esc(c.value)}</div><div class="desc">${esc(c.desc)}</div></div>`).join(''));
  const authz = FINDINGS.find(f => f.id === 'P0-05');
  set('authz-note', authz ? `<strong>${esc(authz.id)} · ${esc(authz.title)}</strong><br>${esc(authz.blocked_reason || authz.evidence)}` : '认证/授权缺口记录见 findings.json。');
}

function renderRuntime(){
  const perf = E().performance || {}, backup = E().backup_restore || {};
  const rows = perf.endpoints || [];
  set('perf-body', rows.map(e => `<tr><td><code>${esc(e.path)}</code></td><td>${e.samples}</td><td>${e.p50_ms} ms</td><td>${e.p95_ms} ms</td><td>${e.max_ms} ms</td><td>${e.throughput_rps}/s</td><td>${e.budget_p95_ms} ms</td><td>${badge(e.p95_pass && e.status_pass && e.throughput_pass ? 'pass' : 'fail')}</td></tr>`).join('') || '<tr><td colspan="8" class="empty">暂无性能证据</td></tr>');
  set('backup-cards', [
    {label:'恢复表数', value:backup.tables ?? '—', desc:`${backup.rows ?? '—'} 行`},
    {label:'恢复耗时（本地）', value:`${backup.rto_seconds ?? '—'}s`, desc:'RTO 目标 ≤60s（本地）'},
    {label:'校验和一致性', value:(backup.checksum_mismatches || []).length === 0 ? 'MATCH' : 'MISMATCH', desc:`verify.sql ${backup.verify_sql_passed ? 'PASS' : 'FAIL'} · alembic ${backup.alembic ?? '—'}`}
  ].map(c => `<div class="metric-card"><div class="label">${esc(c.label)}</div><div class="value">${esc(c.value)}</div><div class="desc">${esc(c.desc)}</div></div>`).join(''));
}

function renderDora(){
  const items = [
    ['部署频率','N/A','无生产部署'],
    ['变更前置时间','N/A','无 commit→生产链路'],
    ['变更失败率','N/A','无生产部署/回滚'],
    ['MTTR','N/A','无生产事故记录']
  ];
  set('dora', items.map(([label,value,desc]) => `<div class="attr"><h3>${esc(label)}</h3><div class="value" style="font-size:22px;font-weight:750">${esc(value)}</div><div class="counts">${esc(desc)}</div></div>`).join(''));
}

function renderProduct(){
  const prod = S.production_evidence || {};
  set('product-panel', `<div class="info-box"><strong>Production Evidence: ${esc(prod.status)}</strong><br>${esc(prod.note || '')}</div>` +
    `<div class="table-card" style="margin-top:12px"><table><thead><tr><th>ID</th><th>Evidence</th><th>Level</th><th>Detail</th></tr></thead><tbody>` +
    (prod.items || []).map(i => `<tr><td>${esc(i.id)}</td><td>${esc(i.name)}</td><td>${levelBadge(i.level)}</td><td>${esc(i.detail)}</td></tr>`).join('') +
    `</tbody></table></div>`);
}

function evidenceValue(key, value){
  if (!value || typeof value !== 'object') return '—';
  if (key === 'tests') return `${value.total ?? '—'} tests · ${value.failures ?? '—'} fail · coverage ${(value.coverage || {}).percent ?? '—'}%`;
  if (key === 'mutation') return `${value.score ?? '—'}% · ${value.killed ?? '—'} killed / ${value.survived ?? '—'} survived`;
  if (key === 'performance') return `${(value.endpoints || []).length} endpoints · worst p95 ${value.endpoints ? Math.max(...value.endpoints.map(e => e.p95_ms)).toFixed(1) : '—'} ms`;
  if (key === 'backup_restore') return `${value.tables ?? '—'} tables · ${value.rows ?? '—'} rows · ${value.rto_seconds ?? '—'}s`;
  if (key === 'check_the_checker') return `${value.detected ?? '—'}/${value.injected ?? '—'} detected`;
  if (key === 'independent_review') return `${value.checks ?? '—'} checks · ${value.mismatches ?? '—'} mismatch`;
  if (key === 'licenses') return `unknown ${value.unknown ?? '—'} · copyleft ${value.copyleft ?? '—'}`;
  if (key === 'secrets' || key === 'security_headers' || key === 'behavior') return value.detail || value.status || '—';
  return value.status || '—';
}

function renderEvidence(){
  const ev = E();
  set('evidence-body', Object.entries(ev).map(([key, value]) => `<tr><td><code>${esc(key)}</code></td><td>${badge(value.status || 'muted')}</td><td>${esc(evidenceValue(key, value))}</td></tr>`).join('') || '<tr><td colspan="3" class="empty">暂无证据</td></tr>');
}

function renderChecks(){
  const checks = S.checks || [];
  set('checks-body', checks.map(item => `<tr><td><strong>${esc(item.title)}</strong><div class="desc"><code>${esc(item.id)}</code></div></td><td>${esc(item.layer)}</td><td>${item.gate ? 'GATE' : 'info'}</td><td>${badge(item.status)}</td><td>${esc(item.detail)}</td><td class="desc">${item.duration_ms ?? '—'} ms</td></tr>`).join('') || '<tr><td colspan="6" class="empty">尚未运行 make health</td></tr>');
}

function renderBlind(){
  const rows = S.blind_spots || [];
  set('blind-body', rows.map(b => `<tr><td><code>${esc(b.id)}</code></td><td>${esc(b.area)}</td><td>${levelBadge(b.evidence_level)}</td><td>${esc(b.risk)}</td><td>${esc(b.plan)}</td><td>${esc(b.owner)}</td></tr>`).join('') || '<tr><td colspan="6" class="empty">暂无盲区</td></tr>');
}

function renderTrend(){
  const history = (S.history || []).filter(h => h.confidence !== undefined).slice(-16);
  const el = document.getElementById('trend');
  if (!history.length) { el.innerHTML = '<div class="empty">暂无趋势；这是 v2 的第一次快照。</div>'; return; }
  const W = 640, H = 140, pad = 22;
  const x = i => pad + i * ((W - pad * 2) / Math.max(history.length - 1, 1));
  const y = v => H - pad - (v / 100) * (H - pad * 2);
  const points = history.map((h, i) => ({x:x(i), y:y(h.confidence), ...h}));
  const line = points.map((p, i) => `${i ? 'L' : 'M'}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ');
  const dots = points.map(p => `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="4" fill="${p.gate === 'PASS' ? '#067647' : '#b42318'}"><title>${esc(p.generated_at)} · confidence ${p.confidence} · Gate ${esc(p.gate)}</title></circle>`).join('');
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="confidence trend">
    <line x1="${pad}" y1="${y(60)}" x2="${W-pad}" y2="${y(60)}" stroke="#b42318" stroke-dasharray="4 4" stroke-width="1" opacity=".5"></line>
    <line x1="${pad}" y1="${H-pad}" x2="${W-pad}" y2="${H-pad}" stroke="#dbe3e8"></line>
    <line x1="${pad}" y1="${pad}" x2="${pad}" y2="${H-pad}" stroke="#dbe3e8"></line>
    <path d="${line}" fill="none" stroke="#1f5f8b" stroke-width="2.4" stroke-linejoin="round" stroke-linecap="round"></path>
    ${dots}
    <text x="${pad}" y="${pad-6}" font-size="10" fill="#5c6b77">confidence 100</text>
    <text x="${pad}" y="${H-4}" font-size="10" fill="#5c6b77">0</text>
  </svg>`;
}

let activeFilter = {severity:'all', status:'all'};
function renderFindings(){
  const rows = FINDINGS.filter(f => (activeFilter.severity === 'all' || f.severity === activeFilter.severity) && (activeFilter.status === 'all' || f.status === activeFilter.status))
    .sort((a,b) => SEV_ORDER[a.severity] - SEV_ORDER[b.severity] || a.id.localeCompare(b.id));
  set('findings-body', rows.map(f => `<tr><td><strong>${esc(f.id)}</strong></td><td>${badge(f.severity, SEV_LABEL[f.severity] || f.severity)}</td><td>${esc(f.domain)}</td><td><strong>${esc(f.title)}</strong><div class="desc">${esc(f.evidence)}</div></td><td>${badge(f.status)}</td><td><div class="desc">${esc(f.owner_role)}</div><div class="desc">验收：${esc(f.acceptance)}</div></td></tr>`).join('') || '<tr><td colspan="6" class="empty">没有匹配项</td></tr>');
}

function renderFilters(){
  const container = document.getElementById('filters');
  const options = [['all','全部'],['P0','P0'],['P1','P1'],['P2','P2'],['fixed','已修复'],['blocked','Blocked'],['planned','计划中']];
  container.innerHTML = '';
  options.forEach(([value,label]) => {
    const button = document.createElement('button');
    button.textContent = label;
    const active = (['P0','P1','P2'].includes(value) && activeFilter.severity === value) || (!['P0','P1','P2'].includes(value) && activeFilter.status === value) || (value === 'all' && activeFilter.severity === 'all' && activeFilter.status === 'all');
    button.className = active ? 'active' : '';
    button.onclick = () => {
      if (['P0','P1','P2'].includes(value)) activeFilter.severity = activeFilter.severity === value ? 'all' : value;
      else if (value === 'all') activeFilter = {severity:'all',status:'all'};
      else activeFilter.status = activeFilter.status === value ? 'all' : value;
      renderFilters(); renderFindings();
    };
    container.appendChild(button);
  });
}

function renderBlocked(){
  const blocked = FINDINGS.filter(f => f.status === 'blocked');
  document.getElementById('blocked-section').hidden = blocked.length === 0;
  set('blocked-body', blocked.map(f => `<div class="blocked-box"><strong>${esc(f.id)} · ${esc(f.title)}</strong><div class="desc">${esc(f.blocked_reason)}</div><div class="desc" style="margin-top:4px">决策点：${esc(f.acceptance)}</div></div>`).join(''));
}

function renderAll(){
  renderTop(); renderLayers(); renderAttributes(); renderTests(); renderSecurity(); renderRuntime(); renderDora(); renderProduct(); renderBlind(); renderEvidence(); renderChecks(); renderTrend(); renderFilters(); renderFindings(); renderBlocked();
  document.getElementById('footer-note').textContent = `由 scripts/build_audit_dashboard.py 生成 · 页面数据 ${PAYLOAD.generated_at} · 无外部网络依赖`;
}

async function refreshFromServer(){
  if (location.protocol === 'file:') return;
  try {
    const response = await fetch('../health/health-snapshot.json', {cache:'no-store'});
    if (!response.ok) return;
    S = await response.json();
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
<title>LangLab 文档与证据入口</title>
<style>
:root{--bg:#f2f5f7;--panel:#fff;--ink:#15222c;--muted:#5c6b77;--line:#dbe3e8;--accent:#0b6b5d;--accent2:#1f5f8b;--ok:#067647;--warn:#b54708}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif}
.wrap{max-width:1100px;margin:0 auto;padding:34px 22px 60px}
.kicker{letter-spacing:.14em;text-transform:uppercase;color:var(--accent);font-size:11px;font-weight:700}
h1{font-size:34px;margin:6px 0 4px;letter-spacing:-.03em}
.sub{color:var(--muted);margin:0 0 24px}
.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}
.card{display:block;background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:18px;color:inherit;text-decoration:none;box-shadow:0 1px 2px rgba(16,24,40,.04);transition:transform .12s ease,box-shadow .12s ease}
.card:hover{transform:translateY(-2px);box-shadow:0 8px 24px rgba(16,24,40,.08);text-decoration:none}
.card h2{margin:0 0 6px;font-size:16px}.card p{margin:0;color:var(--muted);font-size:12px}
.card .metric{margin-top:14px;font-size:24px;font-weight:750;color:var(--accent)}.card .metric small{font-size:11px;color:var(--muted);font-weight:500}
.wide{grid-column:span 2}
.footer{margin-top:28px;padding-top:16px;border-top:1px solid var(--line);color:var(--muted);font-size:12px}
code{background:#eef1f3;padding:1px 5px;border-radius:4px}
@media(max-width:850px){.grid{grid-template-columns:1fr}.wide{grid-column:span 1}}
</style>
</head>
<body>
<div class="wrap">
  <div class="kicker">LangLab · Docs Portal</div>
  <h1>文档与可执行入口</h1>
  <p class="sub">质量证据看板、健康快照、质量框架、盲区、文件台账、ERD、数据控制台与项目文档。</p>
  <div class="grid">
    <a class="card wide" href="audit/project-audit.html">
      <h2>质量证据看板</h2>
      <p>Gate、Quality Confidence、Production Evidence、Known Blind Spots、ISO 25010、变异/性能/恢复证据。</p>
      <div class="metric" id="gate">—<small> Gate</small></div>
    </a>
    <a class="card" href="health/health-snapshot.md">
      <h2>健康快照</h2>
      <p>最新 <code>make health</code> 的 Gate、置信度、证据与人读摘要。</p>
      <div class="metric" id="conf">—<small> Confidence</small></div>
    </a>
    <a class="card" href="quality/health-framework-v2.md">
      <h2>健康框架 v2</h2>
      <p>为什么检查通过不等于质量达标，以及 L0–L5、E0–E4 与反 Goodhart 规则。</p>
      <div class="metric">v2<small> 多层证据</small></div>
    </a>
    <a class="card" href="quality/metrics-catalog.md">
      <h2>指标目录</h2>
      <p>定义、公式、数据源、阈值、负责人、反 Goodhart 说明。</p>
      <div class="metric">GQM<small> 可复算</small></div>
    </a>
    <a class="card" href="quality/quality-attribute-scenarios.md">
      <h2>质量属性场景</h2>
      <p>ISO/IEC 25010 八类属性的刺激—响应—度量—验收。</p>
      <div class="metric">8<small> 属性</small></div>
    </a>
    <a class="card" href="quality/blind-spots.md">
      <h2>盲区清单</h2>
      <p>当前无法验证的真实用户、生产负载、学习效果、授权、许可证等。</p>
      <div class="metric" id="blind">—<small> blind spots</small></div>
    </a>
    <a class="card" href="../file-ledger.html">
      <h2>文件台账</h2>
      <p>全部登记文件的大小、MD5、来源、派生关系和生命周期。</p>
      <div class="metric">__FILES__<small> 个登记文件</small></div>
    </a>
    <a class="card" href="erd.html">
      <h2>数据模型 ERD</h2>
      <p>35 张表（30 基线 + 5 认证）、外键、约束与索引的可视化关系图。</p>
      <div class="metric">35<small> 张表 · 2 视图</small></div>
    </a>
    <a class="card" href="data-console.html">
      <h2>数据控制台</h2>
      <p>Segment 01 的语料、词汇、媒体资产与质量检查视图。</p>
      <div class="metric">66<small> cues · 701 words</small></div>
    </a>
    <a class="card" href="audit/2026-12-06-project-audit.md">
      <h2>审计报告</h2>
      <p>治理审查、发现、证据与限制；v2 质量结论以看板为准。</p>
      <div class="metric">__FINDINGS__<small> 项发现</small></div>
    </a>
    <a class="card" href="audit/remediation-plan.md">
      <h2>整改计划</h2>
      <p>P0/P1/P2 状态、责任人、依赖、验收标准与验证门。</p>
      <div class="metric">__FIXED__<small> fixed · __BLOCKED__ blocked</small></div>
    </a>
    <a class="card" href="../README.md">
      <h2>项目 README</h2>
      <p>快速开始、目录结构、命令、数据基线与已知限制。</p>
      <div class="metric">v0.1<small> 内部阶段</small></div>
    </a>
  </div>
  <div class="footer">由 <code>scripts/build_audit_dashboard.py</code> 生成 · 无外部网络依赖 · 运行 <code>make health</code> 刷新数据</div>
</div>
<script type="application/json" id="payload">__DATA__</script>
<script>
const data = JSON.parse(document.getElementById('payload').textContent);
const s = data.snapshot || {};
document.getElementById('gate').innerHTML = `${(s.gate || {}).status || '—'}<small> Gate</small>`;
document.getElementById('conf').innerHTML = `${(s.confidence || {}).score ?? '—'}<small> /100 Confidence</small>`;
document.getElementById('blind').innerHTML = `${(s.blind_spots || []).length || '—'}<small> blind spots</small>`;
</script>
</body>
</html>
"""


def build_portal(payload: dict) -> str:
    encoded = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    html = PORTAL_TEMPLATE.replace("__DATA__", encoded)
    html = html.replace("__FILES__", str(payload["manifest"].get("total_files", 0)))
    findings = payload.get("findings", {})
    html = html.replace("__FINDINGS__", str(findings.get("total", 0)))
    statuses = findings.get("counts_by_status", {})
    html = html.replace("__FIXED__", str(statuses.get("fixed", 0)))
    return html.replace("__BLOCKED__", str(statuses.get("blocked", 0)))


def main() -> int:
    payload = data_payload()
    AUDIT_HTML.write_text(build_audit_html(payload), encoding="utf-8")
    PORTAL_HTML.write_text(build_portal(payload), encoding="utf-8")
    print(f"wrote {AUDIT_HTML.relative_to(ROOT)} ({AUDIT_HTML.stat().st_size:,} bytes)")
    print(f"wrote {PORTAL_HTML.relative_to(ROOT)} ({PORTAL_HTML.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
