#!/usr/bin/env python3
"""Build docs/erd.html from the live schema and Graphviz.

The generated HTML is self-contained: inline SVG, inline CSS/JS, no external
fonts or network requests. Graphviz `dot` must be installed.
"""

from __future__ import annotations

import html
import json
import subprocess
from pathlib import Path

import psycopg

ROOT = Path("/data/shared/langlab")
DB = "postgresql:///langlab"

DOMAIN_STYLE = {
    "identity": ("#7c3aed", "#f5f3ff"),
    "catalog": ("#0f766e", "#ecfdf5"),
    "media": ("#b45309", "#fffbeb"),
    "language": ("#be123c", "#fff1f2"),
    "learning": ("#1d4ed8", "#eff6ff"),
    "ai": ("#475569", "#f8fafc"),
    "future": ("#64748b", "#f1f5f9"),
}

TABLES = {
    "users": ("identity", [("id", "uuid PK"), ("email", "citext UQ"), ("role", "text"), ("is_demo", "bool"), ("deleted_at", "timestamptz")]),
    "user_profiles": ("identity", [("user_id", "uuid PK/FK"), ("level", "CEFR"), ("interests", "text[] GIN"), ("preferences", "jsonb")]),
    "learning_goals": ("identity", [("id", "uuid PK"), ("user_id", "uuid FK"), ("goal_type", "text"), ("status", "text"), ("deleted_at", "timestamptz")]),
    "platforms": ("catalog", [("id", "uuid PK"), ("slug", "text UQ"), ("name", "text"), ("base_url", "text")]),
    "video_sources": ("catalog", [("id", "uuid PK"), ("platform_id", "uuid FK"), ("external_id", "text UQ"), ("title", "text"), ("license_status", "text"), ("retention_policy", "text"), ("deleted_at", "timestamptz")]),
    "topics": ("catalog", [("id", "uuid PK"), ("slug", "text UQ"), ("name_en/zh", "text"), ("parent_id", "uuid FK")]),
    "video_topics": ("catalog", [("video_source_id", "uuid PK/FK"), ("topic_id", "uuid PK/FK"), ("relevance", "numeric")]),
    "discovery_queries": ("catalog", [("id", "uuid PK"), ("user_id", "uuid FK?"), ("query_type", "text"), ("query_text", "text"), ("result_count", "int")]),
    "discovery_results": ("catalog", [("id", "uuid PK"), ("query_id", "uuid FK"), ("video_source_id", "uuid FK"), ("rank", "int"), ("score", "numeric")]),
    "content_selections": ("catalog", [("id", "uuid PK"), ("user_id", "uuid FK"), ("video_source_id", "uuid FK"), ("query_id", "uuid FK?"), ("reason", "text"), ("status", "text"), ("deleted_at", "timestamptz")]),
    "segments": ("media", [("id", "uuid PK"), ("video_source_id", "uuid FK"), ("idx", "int UQ"), ("start/end", "numeric(10,3)"), ("duration", "generated"), ("status", "text")]),
    "speakers": ("media", [("id", "uuid PK"), ("segment_id", "uuid FK"), ("label", "text UQ"), ("role", "text"), ("color", "text")]),
    "utterances": ("media", [("id", "uuid PK"), ("segment_id", "uuid FK"), ("speaker_id", "uuid FK"), ("idx", "int UQ"), ("text", "text"), ("text_tsv", "tsvector GIN"), ("confidence_avg", "numeric")]),
    "words": ("media", [("id", "uuid PK"), ("language", "text"), ("lemma", "text"), ("normalized", "text UQ"), ("frequency", "int"), ("morphology", "jsonb"), ("relations", "jsonb")]),
    "word_occurrences": ("media", [("id", "uuid PK"), ("word_id", "uuid FK"), ("segment_id", "uuid FK"), ("utterance_id", "uuid FK"), ("speaker_id", "uuid FK"), ("idx", "int UQ"), ("surface", "text"), ("confidence", "numeric")]),
    "pauses": ("media", [("id", "uuid PK"), ("segment_id", "uuid FK"), ("after_occurrence_id", "uuid FK?"), ("start/end", "numeric"), ("duration", "generated"), ("kind", "text")]),
    "media_assets": ("media", [("id", "uuid PK"), ("video_source_id", "uuid FK"), ("segment_id", "uuid FK?"), ("asset_type", "text"), ("object_key", "text UQ"), ("sha256", "char(64)"), ("bytes", "bigint")]),
    "processing_jobs": ("media", [("id", "uuid PK"), ("video_source_id", "uuid FK"), ("job_type", "text"), ("status", "text"), ("input_asset_id", "uuid FK?"), ("output_asset_id", "uuid FK?"), ("params", "jsonb")]),
    "subtitle_versions": ("media", [("id", "uuid PK"), ("video_source_id", "uuid FK"), ("segment_id", "uuid FK?"), ("kind/format/version", "text"), ("content_sha256", "char(64)"), ("is_authoritative", "bool")]),
    "phrases": ("language", [("id", "uuid PK"), ("language", "text"), ("text", "text"), ("normalized", "text UQ"), ("phrase_type", "text"), ("frequency", "int")]),
    "phrase_occurrences": ("language", [("id", "uuid PK"), ("phrase_id", "uuid FK"), ("segment_id", "uuid FK"), ("start_occurrence_id", "uuid FK"), ("end_occurrence_id", "uuid FK"), ("start/end", "numeric")]),
    "grammar_patterns": ("language", [("id", "uuid PK"), ("slug", "text UQ"), ("pattern", "text"), ("level", "CEFR"), ("tags", "text[]"), ("examples", "jsonb")]),
    "grammar_occurrences": ("language", [("id", "uuid PK"), ("pattern_id", "uuid FK"), ("segment_id", "uuid FK"), ("utterance_id", "uuid FK?"), ("start/end_occ", "uuid FK?")]),
    "word_senses": ("language", [("id", "uuid PK"), ("word_id", "uuid FK"), ("sense_no", "int UQ"), ("definition", "text"), ("review_status", "text")]),
    "language_notes": ("language", [("id", "uuid PK"), ("note_type", "text"), ("word_id", "uuid FK?"), ("phrase_id", "uuid FK?"), ("grammar_pattern_id", "uuid FK?"), ("review_status", "text"), ("visibility", "text")]),
    "practice_sessions": ("learning", [("id", "uuid PK"), ("user_id", "uuid FK"), ("segment_id", "uuid FK?"), ("mode", "text"), ("status", "text"), ("score", "numeric")]),
    "practice_events": ("learning", [("id", "uuid PK"), ("session_id", "uuid FK"), ("seq", "int UQ"), ("event_type", "text"), ("target", "one of 4 FKs"), ("prompt/response", "jsonb"), ("score", "numeric")]),
    "mastery_states": ("learning", [("id", "uuid PK"), ("user_id", "uuid FK"), ("item_type", "text"), ("item_id", "uuid"), ("mastery", "numeric"), ("next_review_at", "timestamptz")]),
    "point_ledger": ("learning", [("id", "uuid PK"), ("user_id", "uuid FK"), ("delta", "int <> 0"), ("reason", "text"), ("idempotency_key", "text UQ"), ("created_at", "timestamptz")]),
    "embeddings": ("ai", [("id", "uuid PK"), ("owner_type", "text"), ("owner_id", "uuid"), ("model", "text UQ"), ("embedding", "vector(384)"), ("dim", "int"), ("content_hash", "char(64)")]),
}

FUTURE = {
    "ai_generations": ["id uuid", "target_type/id", "model", "prompt_hash", "review_status"],
    "audit_log": ["id uuid", "actor_id", "action", "entity_type/id", "before/after", "created_at"],
    "learning_paths": ["id uuid", "slug", "steps jsonb", "level"],
    "word_relations": ["from_word_id", "to_word_id", "relation", "weight"],
    "lookup_events": ["id uuid", "user_id", "word_id", "context", "created_at"],
}

EDGES = [
    ("platforms", "video_sources"),
    ("video_sources", "segments"),
    ("video_sources", "video_topics"),
    ("topics", "video_topics"),
    ("discovery_queries", "discovery_results"),
    ("video_sources", "discovery_results"),
    ("discovery_queries", "content_selections"),
    ("video_sources", "content_selections"),
    ("users", "content_selections"),
    ("segments", "speakers"),
    ("segments", "utterances"),
    ("speakers", "utterances"),
    ("segments", "word_occurrences"),
    ("utterances", "word_occurrences"),
    ("speakers", "word_occurrences"),
    ("words", "word_occurrences"),
    ("segments", "pauses"),
    ("word_occurrences", "pauses"),
    ("video_sources", "media_assets"),
    ("segments", "media_assets"),
    ("video_sources", "processing_jobs"),
    ("media_assets", "processing_jobs"),
    ("video_sources", "subtitle_versions"),
    ("segments", "subtitle_versions"),
    ("phrases", "phrase_occurrences"),
    ("word_occurrences", "phrase_occurrences"),
    ("grammar_patterns", "grammar_occurrences"),
    ("utterances", "grammar_occurrences"),
    ("word_occurrences", "grammar_occurrences"),
    ("words", "word_senses"),
    ("words", "language_notes"),
    ("phrases", "language_notes"),
    ("grammar_patterns", "language_notes"),
    ("users", "practice_sessions"),
    ("segments", "practice_sessions"),
    ("practice_sessions", "practice_events"),
    ("users", "mastery_states"),
    ("users", "point_ledger"),
    ("users", "learning_goals"),
    ("users", "user_profiles"),
]

POLY_EDGES = [
    ("words", "embeddings"),
    ("utterances", "embeddings"),
    ("phrases", "embeddings"),
    ("segments", "embeddings"),
    ("users", "audit_log"),
    ("words", "word_relations"),
    ("users", "learning_paths"),
    ("utterances", "lookup_events"),
    ("language_notes", "ai_generations"),
]

DOMAIN_LABEL = {
    "identity": "身份与目标",
    "catalog": "目录与发现",
    "media": "媒体与语料",
    "language": "语言内容",
    "learning": "学习记录与经济",
    "ai": "AI 与检索",
    "future": "v0.2+ 规划（未建表）",
}


def esc(text: str) -> str:
    return html.escape(text, quote=True)


def node_label(name: str, domain: str, columns: list[tuple[str, str]], future: bool = False) -> str:
    border, bg = DOMAIN_STYLE[domain]
    title_bg = border
    rows = ""
    for col, typ in columns:
        if typ:
            rows += (
                f'<TR><TD ALIGN="LEFT"><FONT COLOR="#0f172a">{esc(col)}</FONT></TD>'
                f'<TD ALIGN="LEFT"><FONT COLOR="#64748b">{esc(typ)}</FONT></TD></TR>'
            )
        else:
            rows += (
                f'<TR><TD ALIGN="LEFT" COLSPAN="2"><FONT COLOR="#0f172a">{esc(col)}</FONT></TD></TR>'
            )
    style = 'STYLE="DASHED"' if future else 'STYLE="ROUNDED"'
    return (
        f'<TABLE BORDER="0" CELLBORDER="1" CELLSPACING="0" CELLPADDING="3" '
        f'BGCOLOR="{bg}" COLOR="{border}" {style}>'
        f'<TR><TD COLSPAN="2" BGCOLOR="{title_bg}" ALIGN="CENTER">'
        f'<FONT COLOR="#ffffff"><B>{esc(name)}</B></FONT></TD></TR>{rows}</TABLE>'
    )


def build_dot() -> str:
    lines = [
        "digraph langlab {",
        '  graph [rankdir=TB, splines=true, overlap=false, nodesep=0.35, ranksep=0.75, pad=0.25, fontname="Noto Sans CJK SC", fontsize=11, bgcolor="transparent"];',
        '  node [shape=plaintext, fontname="Noto Sans CJK SC", fontsize=9, margin=0];',
        '  edge [dir=both, arrowtail=none, arrowhead=crow, arrowsize=0.62, color="#94a3b8", penwidth=1.0, fontname="Noto Sans CJK SC", fontsize=8];',
    ]
    for domain in ["identity", "catalog", "media", "language", "learning", "ai"]:
        color, _ = DOMAIN_STYLE[domain]
        lines.append(f'  subgraph cluster_{domain} {{')
        lines.append(f'    label=<<B>{DOMAIN_LABEL[domain]}</B>>;')
        lines.append(f'    fontsize=13; fontcolor="{color}"; color="{color}"; style="rounded"; penwidth=1.2;')
        for name, (dom, cols) in TABLES.items():
            if dom != domain:
                continue
            lines.append(f'    "{name}" [label=<{node_label(name, domain, cols)}>];')
        lines.append("  }")
    lines.append('  subgraph cluster_future {')
    lines.append('    label=<<B>v0.2+ 规划（未建表）</B>>;')
    lines.append('    fontsize=13; fontcolor="#64748b"; color="#94a3b8"; style="rounded,dashed"; penwidth=1.2;')
    for name, cols in FUTURE.items():
        lines.append(
            f'    "{name}" [class="future", label=<{node_label(name, "future", [(c, "") for c in cols], future=True)}>];'
        )
    lines.append("  }")
    for src, dst in EDGES:
        lines.append(f'  "{src}" -> "{dst}";')
    for src, dst in POLY_EDGES:
        cls = ' class="future"' if dst in FUTURE or src in FUTURE else ""
        lines.append(f'  "{src}" -> "{dst}" [style=dashed, color="#94a3b8", arrowhead=none, label="多态"{cls}];')
    lines.append("}")
    return "\n".join(lines)


def table_counts() -> dict[str, int]:
    with psycopg.connect(DB) as conn, conn.cursor() as cur:
        cur.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema='public' AND table_type='BASE TABLE' ORDER BY table_name"
        )
        names = [row[0] for row in cur.fetchall()]
        counts = {}
        for name in names:
            cur.execute(f'SELECT count(*) FROM "{name}"')
            counts[name] = cur.fetchone()[0]
    return counts


def render_html(svg: str, counts: dict[str, int]) -> str:
    total_rows = sum(counts.values())
    info = {
        name: {
            "domain": TABLES.get(name, (None, None))[0] or "future",
            "label": DOMAIN_LABEL[TABLES.get(name, (None, None))[0] or "future"],
            "rows": counts.get(name),
            "columns": TABLES.get(name, (None, None))[1] or [(c, "") for c in FUTURE.get(name, [])],
        }
        for name in [*TABLES, *FUTURE]
    }
    info_json = json.dumps(info, ensure_ascii=False).replace("</", "<\\/")
    legend = "".join(
        f'<span class="dot" style="background:{DOMAIN_STYLE[d][0]}"></span>{DOMAIN_LABEL[d]}'
        for d in ["identity", "catalog", "media", "language", "learning", "ai"]
    )
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>LangLab 数据模型 ERD v0.1</title>
<style>
:root {{ --ink:#0f172a; --muted:#64748b; --line:#e2e8f0; --bg:#f8fafc; --card:#ffffff; --accent:#0f766e; }}
* {{ box-sizing:border-box; }}
html,body {{ margin:0; padding:0; background:var(--bg); color:var(--ink); font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans CJK SC","Microsoft YaHei",sans-serif; }}
body {{ line-height:1.5; }}
header {{ padding:22px 28px 18px; background:linear-gradient(135deg,#0f172a 0%,#134e4a 60%,#0f766e 100%); color:#fff; }}
h1 {{ margin:0 0 6px; font-size:24px; letter-spacing:.3px; }}
.sub {{ color:#cbd5e1; font-size:13px; }}
.badges {{ display:flex; flex-wrap:wrap; gap:8px; margin-top:14px; }}
.badge {{ border:1px solid rgba(255,255,255,.25); background:rgba(255,255,255,.08); padding:4px 10px; border-radius:999px; font-size:12px; }}
.badge b {{ color:#5eead4; }}
main {{ padding:18px 24px 30px; }}
.panel {{ background:var(--card); border:1px solid var(--line); border-radius:14px; box-shadow:0 1px 2px rgba(15,23,42,.04); }}
.toolbar {{ display:flex; flex-wrap:wrap; align-items:center; gap:10px; padding:12px 14px; border-bottom:1px solid var(--line); position:sticky; top:0; z-index:5; background:rgba(255,255,255,.96); backdrop-filter:blur(6px); border-radius:14px 14px 0 0; }}
.toolbar input {{ width:230px; padding:7px 10px; border:1px solid #cbd5e1; border-radius:8px; font-size:13px; outline:none; }}
.toolbar input:focus {{ border-color:var(--accent); box-shadow:0 0 0 3px rgba(15,118,110,.12); }}
.btn {{ padding:6px 10px; border:1px solid #cbd5e1; background:#fff; border-radius:8px; cursor:pointer; font-size:12px; color:#334155; }}
.btn:hover {{ border-color:var(--accent); color:var(--accent); }}
.btn.on {{ background:#0f766e; border-color:#0f766e; color:#fff; }}
.legend {{ display:flex; flex-wrap:wrap; gap:10px 16px; padding:10px 14px; border-bottom:1px solid var(--line); color:var(--muted); font-size:12px; }}
.legend span {{ display:inline-flex; align-items:center; gap:6px; }}
.dot {{ width:9px; height:9px; border-radius:50%; display:inline-block; }}
.erd-wrap {{ overflow:auto; max-height:76vh; background:
  radial-gradient(circle at 1px 1px, #e2e8f0 1px, transparent 1px) 0 0/18px 18px; padding:8px; }}
#erd svg {{ display:block; max-width:none; height:auto; }}
#erd .node {{ cursor:pointer; }}
#erd .node.hit TABLE {{ filter:drop-shadow(0 0 6px rgba(15,118,110,.55)); }}
#erd .node.dim {{ opacity:.22; }}
#erd .edge.hit {{ stroke:#0f766e !important; stroke-width:2.2 !important; }}
.side {{ display:grid; grid-template-columns:1fr 300px; gap:16px; }}
@media (max-width:900px) {{ .side {{ grid-template-columns:1fr; }} .toolbar input {{ width:100%; }} }}
.info {{ padding:16px; height:fit-content; position:sticky; top:76px; }}
.info h3 {{ margin:0 0 4px; font-size:15px; }}
.info .muted {{ color:var(--muted); font-size:12px; }}
.info table {{ width:100%; border-collapse:collapse; margin-top:10px; font-size:12px; }}
.info td {{ border-top:1px solid #f1f5f9; padding:5px 2px; vertical-align:top; }}
.info td:first-child {{ color:#334155; font-family:ui-monospace,SFMono-Regular,Menlo,monospace; }}
.info td:last-child {{ color:var(--muted); }}
.kpis {{ display:grid; grid-template-columns:repeat(4,1fr); gap:10px; margin-bottom:16px; }}
.kpi {{ background:#fff; border:1px solid var(--line); border-radius:12px; padding:12px 14px; }}
.kpi .n {{ font-size:22px; font-weight:700; color:#0f766e; }}
.kpi .l {{ color:var(--muted); font-size:12px; margin-top:2px; }}
@media (max-width:700px) {{ .kpis {{ grid-template-columns:repeat(2,1fr); }} header {{ padding:18px; }} main {{ padding:14px; }} }}
footer {{ color:var(--muted); font-size:12px; padding:12px 4px 0; }}
footer code {{ background:#eef2ff; padding:1px 5px; border-radius:4px; }}
</style>
</head>
<body>
<header>
  <h1>LangLab 数据模型 ERD · v0.1</h1>
  <div class="sub">PostgreSQL 30 张核心表 · 6 个领域 · 认证表 5 张见 ADR 0008；实线为已实现，虚线为 v0.2+ 规划；点击表查看行数与关键列</div>
  <div class="badges">
    <span class="badge"><b>30</b> 张表</span>
    <span class="badge"><b>2</b> 个视图</span>
    <span class="badge"><b>1</b> 个 HNSW 索引</span>
    <span class="badge"><b>{total_rows:,}</b> 行（全部表合计）</span>
    <span class="badge">PostgreSQL 14.24 实测</span>
  </div>
</header>
<main>
  <div class="kpis">
    <div class="kpi"><div class="n">66</div><div class="l">cue / utterances</div></div>
    <div class="kpi"><div class="n">701</div><div class="l">词级 occurrence</div></div>
    <div class="kpi"><div class="n">275</div><div class="l">去重词条</div></div>
    <div class="kpi"><div class="n">13</div><div class="l">停顿</div></div>
  </div>
  <div class="side">
    <div class="panel">
      <div class="toolbar">
        <input id="search" type="search" placeholder="搜索表名，如 occurrence / users" autocomplete="off">
        <button class="btn" id="fit">适合宽度</button>
        <button class="btn" id="zoomIn">放大</button>
        <button class="btn" id="zoomOut">缩小</button>
        <button class="btn on" id="toggleFuture">显示 v0.2+</button>
      </div>
      <div class="legend">{legend}
        <span><span style="width:18px;border-top:2px solid #94a3b8"></span>1:N 关系</span>
        <span><span style="width:18px;border-top:2px dashed #94a3b8"></span>多态/规划</span>
      </div>
      <div class="erd-wrap"><div id="erd">{svg}</div></div>
    </div>
    <aside class="panel info" id="info">
      <h3>数据模型说明</h3>
      <p class="muted">点击左侧任意表查看当前行数与关键列。实线表为 v0.1 已建；虚线表为规划，不在当前数据库。</p>
      <table>
        <tr><td>核心事实</td><td>视频、片段、cue、词级 occurrence、学习事件</td></tr>
        <tr><td>关系</td><td>外键 + 唯一约束 + 多态 owner</td></tr>
        <tr><td>搜索</td><td>utterances.text_tsv + GIN；trgm 辅助</td></tr>
        <tr><td>向量</td><td>embeddings.vector(384) + HNSW（当前空）</td></tr>
        <tr><td>对象</td><td>media_assets 只存 URI/sha256/bytes</td></tr>
      </table>
    </aside>
  </div>
  <footer>
    数据快照：<code>langlab</code> · 生成脚本 <code>scripts/build_erd.py</code> · 结构以 <code>db/schema.sql</code> 为准 · 详细说明见 <code>docs/data-model.md</code>
  </footer>
</main>
<script>
const INFO = {info_json};
const erd = document.getElementById('erd');
const svg = erd.querySelector('svg');
const info = document.getElementById('info');
let scale = 1;
function applyScale() {{
  if (!svg) return;
  svg.style.width = Math.round(scale * 100) + '%';
  svg.style.maxWidth = 'none';
}}
function fit() {{
  if (!svg) return;
  const wrap = document.querySelector('.erd-wrap');
  const vb = svg.viewBox && svg.viewBox.baseVal;
  if (vb && vb.width) {{
    scale = Math.max(0.35, Math.min(1.6, (wrap.clientWidth - 24) / vb.width));
    applyScale();
  }}
}}
document.getElementById('fit').onclick = fit;
document.getElementById('zoomIn').onclick = () => {{ scale = Math.min(3, scale * 1.2); applyScale(); }};
document.getElementById('zoomOut').onclick = () => {{ scale = Math.max(0.25, scale / 1.2); applyScale(); }};
let futureOn = true;
document.getElementById('toggleFuture').onclick = (e) => {{
  futureOn = !futureOn;
  e.currentTarget.classList.toggle('on', futureOn);
  document.querySelectorAll('#erd .node.future').forEach(n => n.style.display = futureOn ? '' : 'none');
  const c = [...document.querySelectorAll('#erd g.cluster')].find(g => (g.querySelector('title')?.textContent || '').includes('future'));
  if (c) c.style.display = futureOn ? '' : 'none';
  document.querySelectorAll('#erd .edge').forEach(edge => {{
    if ((edge.getAttribute('class')||'').includes('future')) edge.style.display = futureOn ? '' : 'none';
  }});
}};
document.getElementById('search').addEventListener('input', (e) => {{
  const q = e.target.value.trim().toLowerCase();
  document.querySelectorAll('#erd .node').forEach(n => {{
    n.classList.remove('dim','hit');
    if (!q) return;
    const id = nodeName(n).toLowerCase();
    if (id.includes(q)) n.classList.add('hit'); else n.classList.add('dim');
  }});
}});
function nodeName(n) {{
  const t = n.querySelector('title');
  return (t ? t.textContent : (n.id || '')).trim();
}}
if (svg) {{
  svg.addEventListener('click', (e) => {{
    const g = e.target.closest('g.node');
    if (!g) return;
    const id = nodeName(g);
    const d = INFO[id];
    if (!d) return;
    const rows = d.rows === null || d.rows === undefined ? '—（规划表）' : d.rows.toLocaleString();
    const cols = (d.columns || []).map(c => `<tr><td>${{escapeHtml(c[0])}}</td><td>${{escapeHtml(c[1]||'')}}</td></tr>`).join('');
    info.innerHTML = `<h3>${{escapeHtml(id)}}</h3><div class="muted">${{escapeHtml(d.label)}} · 当前行数 ${{rows}}</div>
      <table>${{cols || '<tr><td colspan="2" class="muted">v0.2+ 规划，未建表</td></tr>'}}</table>
      <p class="muted" style="margin-top:12px">实线表在 <code>db/schema.sql</code> 中存在；点击其他表继续查看。</p>`;
  }});
  document.querySelectorAll('#erd .node.future').forEach(n => n.classList.add('future'));
  setTimeout(fit, 50);
}}
function escapeHtml(s) {{ return String(s).replace(/[&<>"']/g, c => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c])); }}
</script>
</body>
</html>
"""


def main() -> None:
    dot = build_dot()
    (ROOT / "docs/erd.dot").write_text(dot, encoding="utf-8")
    proc = subprocess.run(
        ["dot", "-Tsvg"],
        input=dot.encode("utf-8"),
        capture_output=True,
        check=True,
    )
    svg = proc.stdout.decode("utf-8")
    # Strip the XML declaration/doctype; inline SVG must start with <svg>.
    start = svg.find("<svg")
    if start < 0:
        raise RuntimeError(svg[:200])
    svg = svg[start:]
    counts = table_counts()
    html_text = render_html(svg, counts)
    (ROOT / "docs/erd.html").write_text(html_text, encoding="utf-8")
    print("wrote docs/erd.html", len(html_text), "bytes;", len(counts), "tables")


if __name__ == "__main__":
    main()
