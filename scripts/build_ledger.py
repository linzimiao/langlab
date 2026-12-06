#!/usr/bin/env python3
"""Generate MANIFEST.md and the self-contained file-ledger.html from MANIFEST.yaml.

Usage:
    python3 scripts/build_ledger.py

No network access, no third-party frontend assets. Requires PyYAML.
"""
from __future__ import annotations

import hashlib
import html
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "MANIFEST.yaml"
OUT_MD = ROOT / "MANIFEST.md"
OUT_HTML = ROOT / "file-ledger.html"

CAT_LABEL = {
    "source": "源文件",
    "intermediate": "中间件",
    "final": "交付物",
    "evidence": "证据",
    "doc": "文档",
    "script": "脚本",
    "temp": "临时文件",
    "environment": "环境缓存",
}
STATUS_LABEL = {
    "active": "使用中",
    "archived": "已归档",
    "temp": "临时",
    "deprecated": "已弃用",
    "missing": "缺失",
    "draft": "草稿",
}
RET_LABEL = {
    "permanent": "永久保留",
    "project-lifetime": "项目周期",
    "evidence-archive": "证据归档",
    "until-superseded": "新版替代",
    "with-artifact": "随交付物",
    "delete-after-acceptance": "验收后删除",
    "immediate": "立即清理",
    "environment-cache": "环境缓存",
}
REBUILD_LABEL = {
    "yes": "可重建",
    "partial": "部分可重建",
    "no": "不可重建",
    "external": "需外部源",
    "unknown": "待确认",
}


def fmt_bytes(n: int | None) -> str:
    if n is None:
        return "—"
    units = ["B", "KiB", "MiB", "GiB", "TiB"]
    v = float(n)
    for u in units:
        if v < 1024 or u == units[-1]:
            if u == "B":
                return f"{int(v)} B"
            return f"{v:.2f} {u}" if u in ("GiB", "TiB") else f"{v:.1f} {u}"
        v /= 1024
    return f"{n} B"


def esc(s) -> str:
    return html.escape("" if s is None else str(s), quote=True)


def md5_file(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def md_cell(s) -> str:
    return str(s).replace("|", "\\|").replace("\n", " ")


def load() -> dict:
    with open(MANIFEST, encoding="utf-8") as f:
        doc = yaml.safe_load(f)
    if not isinstance(doc, dict) or "files" not in doc:
        raise SystemExit("MANIFEST.yaml 结构不合法")
    return doc


def build_stats(doc: dict) -> dict:
    files = doc["files"]
    project = [f for f in files if f.get("scope") == "project"]
    platform = [f for f in files if f.get("scope") == "platform"]
    env = [f for f in files if f.get("scope") == "environment"]
    by_cat = {}
    for f in project:
        d = by_cat.setdefault(f["category"], {"count": 0, "bytes": 0})
        d["count"] += 1
        d["bytes"] += f.get("size_bytes") or 0
    platform_by_cat = {}
    for f in platform:
        d = platform_by_cat.setdefault(f["category"], {"count": 0, "bytes": 0})
        d["count"] += 1
        d["bytes"] += f.get("size_bytes") or 0
    status = {}
    for f in project:
        status[f["status"]] = status.get(f["status"], 0) + 1
    platform_status = {}
    for f in platform:
        platform_status[f["status"]] = platform_status.get(f["status"], 0) + 1
    temp = [f for f in project if f["status"] == "temp"]
    return {
        "project": project,
        "platform": platform,
        "env": env,
        "by_cat": by_cat,
        "platform_by_cat": platform_by_cat,
        "status": status,
        "platform_status": platform_status,
        "temp": temp,
        "temp_bytes": sum(f.get("size_bytes") or 0 for f in temp),
        "active_total": status.get("active", 0) + platform_status.get("active", 0),
    }


def path_rel(f: dict) -> str:
    p = f["path"]
    for marker in ("/media-lab/", "/langlab/"):
        if marker in p:
            return p.split(marker, 1)[1]
    return p


def path_display(f: dict) -> str:
    rel = path_rel(f)
    if f.get("scope") == "project":
        return f"media-lab/{rel}"
    if f.get("scope") == "platform":
        return f"langlab/{rel}"
    return rel


def short_hash(f: dict) -> str:
    c = f.get("checksum") or ""
    return c.replace("md5:", "")[:12] if c else "—"


def key_table(doc: dict) -> list[dict]:
    by = {path_rel(f): f for f in doc["files"]}
    keys = [
        ("FIN-004", "out/seg01_verbatim.srt"),
        ("FIN-005", "out/seg01_verbatim_words.json"),
        ("DOC-002", "out/seg01_qc_report.md"),
        ("DOC-001", "out/seg01_crosscheck_burnedin.md"),
        ("FIN-002", "out/seg01_cleaned_reference_only.srt"),
        ("FIN-001", "audio/seg01_16k_mono.wav"),
        ("FIN-003", "out/seg01_prototype.html"),
        ("EVD-008", "out/prototype_desktop.png"),
        ("EVD-009", "out/prototype_mobile.png"),
        ("TMP-044", "work/proto_media.mp4"),
    ]
    rows = []
    for want, p in keys:
        f = by[p]
        rows.append({"want": want, "file": f})
    return rows


def build_markdown(doc: dict) -> str:
    st = build_stats(doc)
    totals = doc["totals"]
    lines: list[str] = []
    a = lines.append
    a("# langlab 文件台账")
    a("")
    a(f"> 生成时间：{doc['generated_at']} · 数据源：[MANIFEST.yaml](MANIFEST.yaml) · 生成器：[scripts/build_ledger.py](scripts/build_ledger.py)")
    a("")
    a("本文件是 `MANIFEST.yaml` 的可读镜像；逐文件明细以 YAML 与交互式 [file-ledger.html](file-ledger.html) 为准。")
    a("")
    a("## 1. 总览")
    a("")
    a("| 范围 | 文件数 | 大小 |")
    a("| --- | ---: | ---: |")
    a(f"| 媒体项目文件（`/data/shared/media-lab`） | {totals['project_files']} | {fmt_bytes(totals['project_bytes'])} |")
    a(f"| 平台文件（`/data/shared/langlab`） | {len(st['platform'])} | {fmt_bytes(totals.get('platform_bytes', 0))} |")
    a(f"| 环境缓存（模型） | {totals['environment_files']} | {fmt_bytes(totals['environment_bytes'])} |")
    a(f"| 合计 | {totals['total_files']} | {fmt_bytes(totals['total_bytes'])} |")
    a(f"| 缺失记录（不计入合计） | {totals['missing_entries']} | — |")
    a("")
    a("**一句话结论：** 7 项媒体主要交付物、2 张验收截图、临时 MP4 与源音频均在；同时平台目录已落地数据架构文档、35 表数据库、邮箱魔法链接认证、只读/登录后写 API、ERD 与数据验收台。完整原视频 `src/video_raw.m4s` 已删除，因此 90 张字幕截图与关键帧是本地唯一影像证据，不可从本地原视频重建。")
    a("")
    a("## 2. 分类统计（媒体项目与平台文件）")
    a("")
    a("| 类别 | 数量 | 大小 | 说明 |")
    a("| --- | ---: | ---: | --- |")
    cat_note = {
        "source": "公开源流与原型模板",
        "intermediate": "可再生的中间产物",
        "final": "对外交付物",
        "evidence": "ASR/VAD/截图/日志等证据",
        "doc": "质检与校对文档",
        "script": "可复用脚本",
        "temp": "待清理临时文件",
        "environment": "模型缓存（单列）",
    }
    for cat in ["source", "intermediate", "final", "evidence", "doc", "script", "temp"]:
        d = st["by_cat"].get(cat, {"count": 0, "bytes": 0})
        a(f"| {CAT_LABEL[cat]}（{cat}） | {d['count']} | {fmt_bytes(d['bytes'])} | {cat_note.get(cat, '')} |")
    a(f"| 环境缓存（environment） | {totals['environment_files']} | {fmt_bytes(totals['environment_bytes'])} | 不计入项目 Git |")
    a("")
    a("平台文件分类（`/data/shared/langlab`，不含生成索引自身）：")
    a("")
    a("| 类别 | 数量 | 大小 | 说明 |")
    a("| --- | ---: | ---: | --- |")
    for cat in ["source", "intermediate", "final", "evidence", "doc", "script", "temp"]:
        d = st["platform_by_cat"].get(cat)
        if not d:
            continue
        a(f"| {CAT_LABEL[cat]}（{cat}） | {d['count']} | {fmt_bytes(d['bytes'])} | {cat_note.get(cat, '')} |")
    a("")
    a("状态分布（媒体项目文件）：" + " · ".join(
        f"{STATUS_LABEL.get(k, k)} {v}" for k, v in sorted(st["status"].items(), key=lambda x: -x[1])))
    a("")
    a("状态分布（平台文件）：" + " · ".join(
        f"{STATUS_LABEL.get(k, k)} {v}" for k, v in sorted(st["platform_status"].items(), key=lambda x: -x[1])))
    a("")
    a("## 3. 关键交付物与待处理项")
    a("")
    a("| 台账 ID | 文件 | 大小 | 状态 | 保留策略 | MD5（前 12 位） |")
    a("| --- | --- | ---: | --- | --- | --- |")
    for row in key_table(doc):
        f = row["file"]
        a(f"| {f['id']} | `{md_cell(path_rel(f))}` | {fmt_bytes(f.get('size_bytes'))} | "
          f"{STATUS_LABEL.get(f['status'], f['status'])} | {RET_LABEL.get(f['retention'], f['retention'])} | `{short_hash(f)}` |")
    a("")
    a("注意：`TMP-044` 是唯一独立视频片段，标记为 `temp / delete-after-acceptance`；HTML 内嵌其 base64 副本。删除前必须确认 HTML 可正常播放。")
    a("")
    a("平台关键交付物（数据底座 v0.1）：")
    a("")
    a("| 台账 ID | 文件 | 大小 | 状态 | 保留策略 | MD5（前 12 位） |")
    a("| --- | --- | ---: | --- | --- | --- |")
    platform_keys = [
        "db/schema.sql",
        "db/seed_seg01.py",
        "db/verify.sql",
        "api/main.py",
        "api/openapi.json",
        "docs/data-architecture.md",
        "docs/data-model.md",
        "docs/data-governance.md",
        "docs/erd.html",
        "docs/console-data.json",
        "docs/data-console.html",
        "artifacts/data-foundation-erd.png",
        "artifacts/data-console-overview.png",
    ]
    platform_by_rel = {path_rel(f): f for f in st["platform"]}
    for rel in platform_keys:
        f = platform_by_rel[rel]
        a(f"| {f['id']} | `langlab/{md_cell(rel)}` | {fmt_bytes(f.get('size_bytes'))} | "
          f"{STATUS_LABEL.get(f['status'], f['status'])} | {RET_LABEL.get(f['retention'], f['retention'])} | `{short_hash(f)}` |")
    a("")
    a("生成索引 `MANIFEST.yaml`、`MANIFEST.md` 与 `file-ledger.html` 不纳入自身清单，避免自引用校验和；它们的生成器为 `scripts/build_ledger.py`。")
    a("")
    a("## 4. 派生谱系")
    a("")
    a("```text")
    a("完整原视频 MIS-001（已删除，20,012,193 B）")
    a("├── 音频流 SRC-001 → 全片 WAV INT-001 → 段落 WAV FIN-001")
    a("│   └── ASR pass1/pass2/medium（EVD-010/011/012）+ VAD/说话人（EVD-014/132/030）")
    a("│       └── 逐词 JSON FIN-005")
    a("│           ├── 逐字 SRT FIN-004")
    a("│           ├── 清理版 SRT FIN-002")
    a("│           └── HTML 原型 FIN-003")
    a("├── 临时视频 TMP-044（由视频流+音频流转码）")
    a("│   └── HTML 原型 FIN-003（内嵌视频+封面 INT-004）")
    a("│       ├── 桌面截图 EVD-008")
    a("│       └── 移动截图 EVD-009")
    a("└── 烧录字幕截图 EVD-033…（90 帧）+ 关键帧 EVD-015…")
    a("    └── 校对报告 DOC-001 → 质检报告 DOC-002")
    a("```")
    a("")
    a(f"## 5. 逐文件台账（媒体项目，{len(st['project'])} 项，完整字段）")
    a("")
    cols = ["ID", "当前路径", "未来规范路径（相对 langlab）",
            "类别", "用途", "来源", "派生自", "使用者", "格式", "版本", "大小",
            "状态", "保留策略", "删除条件", "负责人", "可重建", "MD5（前 12 位）", "备注"]
    a("| " + " | ".join(cols) + " |")
    a("| " + " | ".join("---:" if c == "大小" else "---" for c in cols) + " |")
    for f in sorted(st["project"], key=lambda x: x["id"]):
        rb = REBUILD_LABEL.get(f.get("rebuildable"), f.get("rebuildable", "—"))
        if f.get("rebuild_note"):
            rb += " · " + f["rebuild_note"]
        cells = [
            f["id"],
            f"`{md_cell(path_display(f))}`",
            md_cell(f.get("future_path") or "—"),
            CAT_LABEL.get(f["category"], f["category"]),
            md_cell(f.get("purpose", "—")),
            md_cell(f.get("source", "—")),
            md_cell(", ".join(f.get("derived_from") or []) or "—"),
            md_cell(", ".join(f.get("used_by") or []) or "—"),
            f["format"],
            md_cell(f.get("version", "—")),
            fmt_bytes(f.get("size_bytes")),
            STATUS_LABEL.get(f["status"], f["status"]),
            RET_LABEL.get(f["retention"], f["retention"]),
            md_cell(f.get("delete_when", "—")),
            md_cell(f.get("owner", "—")),
            md_cell(rb),
            f"`{short_hash(f)}`",
            md_cell(f.get("notes", "—")),
        ]
        a("| " + " | ".join(cells) + " |")
    a("")
    a(f"## 6. 平台文件（langlab，{len(st['platform'])} 项，完整字段）")
    a("")
    a("范围为 `/data/shared/langlab` 下的文档、脚本、数据库、API、静态交付物与验收截图；生成索引自身不列入。")
    a("")
    cols = ["ID", "当前路径", "类别", "用途", "来源", "派生自", "使用者", "格式", "版本",
            "大小", "状态", "保留策略", "删除条件", "负责人", "可重建", "MD5（前 12 位）", "备注"]
    a("| " + " | ".join(cols) + " |")
    a("| " + " | ".join("---:" if c == "大小" else "---" for c in cols) + " |")
    for f in sorted(st["platform"], key=lambda x: x["id"]):
        rb = REBUILD_LABEL.get(f.get("rebuildable"), f.get("rebuildable", "—"))
        if f.get("rebuild_note"):
            rb += " · " + f["rebuild_note"]
        cells = [
            f["id"],
            f"`{md_cell(path_display(f))}`",
            CAT_LABEL.get(f["category"], f["category"]),
            md_cell(f.get("purpose", "—")),
            md_cell(f.get("source", "—")),
            md_cell(", ".join(f.get("derived_from") or []) or "—"),
            md_cell(", ".join(f.get("used_by") or []) or "—"),
            f["format"],
            md_cell(f.get("version", "—")),
            fmt_bytes(f.get("size_bytes")),
            STATUS_LABEL.get(f["status"], f["status"]),
            RET_LABEL.get(f["retention"], f["retention"]),
            md_cell(f.get("delete_when", "—")),
            md_cell(f.get("owner", "—")),
            md_cell(rb),
            f"`{short_hash(f)}`",
            md_cell(f.get("notes", "—")),
        ]
        a("| " + " | ".join(cells) + " |")
    a("")
    a(f"## 7. 环境缓存（{len(st['env'])} 项，不计入项目 Git，完整字段）")
    a("")
    cols = ["ID", "路径（相对 media-lab）", "用途", "来源", "格式", "版本",
            "大小", "状态", "保留策略", "删除条件", "负责人", "可重建",
            "MD5（前 12 位）", "备注"]
    a("| " + " | ".join(cols) + " |")
    a("| " + " | ".join("---:" if c == "大小" else "---" for c in cols) + " |")
    for f in sorted(st["env"], key=lambda x: x["id"]):
        rb = REBUILD_LABEL.get(f.get("rebuildable"), f.get("rebuildable", "—"))
        if f.get("rebuild_note"):
            rb += " · " + f["rebuild_note"]
        cells = [
            f["id"],
            f"`{md_cell(path_display(f))}`",
            md_cell(f.get("purpose", "—")),
            md_cell(f.get("source", "—")),
            f["format"],
            md_cell(f.get("version", "—")),
            fmt_bytes(f.get("size_bytes")),
            STATUS_LABEL.get(f["status"], f["status"]),
            RET_LABEL.get(f["retention"], f["retention"]),
            md_cell(f.get("delete_when", "—")),
            md_cell(f.get("owner", "—")),
            md_cell(rb),
            f"`{short_hash(f)}`",
            md_cell(f.get("notes", "—")),
        ]
        a("| " + " | ".join(cells) + " |")
    a("")
    a("## 8. 已确认的不一致与待处理项")
    a("")
    a("1. **完整原视频缺失**：`src/video_raw.m4s` 不存在（原 20,012,193 B）；仅存 `src/audio_raw.m4s` 与临时 `work/proto_media.mp4`。")
    a("2. **临时 MP4 未删除**：`work/proto_media.mp4`，5,316,138 B，`temp / delete-after-acceptance`；HTML 内含 base64 副本。")
    a("3. **构建脚本与最终词数不一致**：`work/build_outputs.py` 断言 698 词，最终 `seg01_verbatim_words.json` 为 701 词；脚本标记 `deprecated`。")
    a("4. **敏感/过期临时文件**：`work/cookies.txt`、`work/cookies2.txt`、3 个 `*_url.txt`、`view.json`/`playurl*.json`；均标记 `immediate`，本次未删除。")
    a("5. **空日志**：`logs/dl_medium.log`、`logs/dl_model2.log` 为 0 B；无信息量，标记待清理。")
    a("6. **模型缓存体积大**：38 个文件 4.45 GiB，已单独列出并记录 md5；建议保留在环境层，不进入项目 Git。")
    a("7. **原视频删除的连带影响**：90 张字幕截图、关键帧、临时 MP4 均无法从本地原视频重建；截图类证据应优先归档。")
    a("8. **生成索引自引用**：`MANIFEST.yaml`、`MANIFEST.md`、`file-ledger.html` 是本台账的生成器/镜像，不列入自身清单，以避免校验和自引用；它们仍由 Git 与构建过程管理。")
    a("")
    a("## 9. 字段说明")
    a("")
    a("| 字段 | 含义 |")
    a("| --- | --- |")
    a("| `id` | 台账内稳定标识，按类别与路径排序分配 |")
    a("| `path` | 当前真实路径，本次治理不移动、不覆盖 |")
    a("| `future_path` | 未来规范路径（相对 langlab）；`null` 表示临时文件或环境缓存不进入规范结构 |")
    a("| `category` | source / intermediate / final / evidence / doc / script / temp / environment |")
    a("| `purpose` | 文件用途与内容一句话说明 |")
    a("| `source` | 来源或生成方式 |")
    a("| `derived_from` / `used_by` | 上游输入 / 下游消费者（台账 ID） |")
    a("| `format` / `version` | 格式与版本标识 |")
    a("| `status` | active / archived / temp / deprecated / missing |")
    a("| `retention` | 保留策略；`delete_when` 为删除条件 |")
    a("| `owner` | 资产负责人 |")
    a("| `rebuildable` / `rebuild_note` | 可重建性与重建方式/限制 |")
    a("| `checksum` | 2026-12-06 实测 md5（缺失文件为 null） |")
    a("| `notes` | 备注、限制与已知问题 |")
    a("")
    a("---")
    a("")
    a("治理规则见 [docs/file-lifecycle.md](docs/file-lifecycle.md)；本次治理决策见 [docs/adr/0001-file-governance.md](docs/adr/0001-file-governance.md)。")
    a("")
    return "\n".join(lines)


def build_html(doc: dict, manifest_md5: str) -> str:
    st = build_stats(doc)
    totals = doc["totals"]
    files = doc["files"]
    missing = doc.get("missing", [])
    by = {path_rel(f): f for f in files}
    by_id = {f["id"]: f for f in files}
    for m in missing:
        by_id[m["id"]] = m

    def nid(p: str) -> str:
        return by[p]["id"]

    lineages = [
        {"label": "源素材", "hint": "视频已删除", "nodes": ["MIS-001", nid("work/proto_media.mp4"), nid("out/seg01_prototype.html")]},
        {"label": "音频", "hint": "公开流 → 16k 单声道", "nodes": [nid("src/audio_raw.m4s"), nid("audio/full_16k_mono.wav"), nid("audio/seg01_16k_mono.wav")]},
        {"label": "识别", "hint": "3 轮 ASR + VAD/说话人", "nodes": [nid("work/asr_large_v3_pass1.json"), nid("work/asr_large_v3_pass2_novad.json"), nid("work/asr_medium_en.json"), nid("out/seg01_verbatim_words.json")]},
        {"label": "文本", "hint": "逐字稿与参考版", "nodes": [nid("out/seg01_verbatim_words.json"), nid("out/seg01_verbatim.srt"), nid("out/seg01_cleaned_reference_only.srt")]},
        {"label": "呈现", "hint": "单文件原型", "nodes": [nid("out/seg01_prototype.html"), nid("out/prototype_desktop.png"), nid("out/prototype_mobile.png")]},
        {"label": "证据", "hint": "烧录字幕 → 校对/质检", "nodes": [nid("work/subs/s_001.png"), nid("work/frames/k_129.4.jpg"), nid("out/seg01_crosscheck_burnedin.md"), nid("out/seg01_qc_report.md")]},
        {"label": "数据底座", "hint": "schema → seed → 导出", "nodes": [nid("db/schema.sql"), nid("db/seed_seg01.py"), nid("docs/console-data.json"), nid("docs/data-console.html")]},
        {"label": "数据可视化", "hint": "ERD 生成链", "nodes": [nid("scripts/build_erd.py"), nid("docs/erd.dot"), nid("docs/erd.html"), nid("artifacts/data-foundation-erd.png")]},
    ]

    data = {
        "files": files,
        "missing": missing,
        "lineages": lineages,
        "totals": totals,
        "generated_at": doc["generated_at"],
        "manifest_md5": manifest_md5,
        "labels": {
            "cat": CAT_LABEL,
            "status": STATUS_LABEL,
            "ret": RET_LABEL,
            "rebuild": REBUILD_LABEL,
        },
    }
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")

    stats = {
        "total": totals["total_files"],
        "project": totals["project_files"],
        "platform": len(st["platform"]),
        "env": totals["environment_files"],
        "total_bytes": totals["total_bytes"],
        "project_bytes": totals["project_bytes"],
        "platform_bytes": totals.get("platform_bytes", 0),
        "env_bytes": totals["environment_bytes"],
        "active": st["active_total"],
        "active_project": st["status"].get("active", 0),
        "active_platform": st["platform_status"].get("active", 0),
        "temp": st["status"].get("temp", 0),
        "archived": st["status"].get("archived", 0),
        "temp_bytes": st["temp_bytes"],
    }
    stats_json = json.dumps(stats, ensure_ascii=False)

    html_text = HTML_TEMPLATE.replace("__DATA__", payload).replace("__STATS__", stats_json)
    return html_text


HTML_TEMPLATE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>langlab 文件台账 · 文件治理 v0.1</title>
<style>
:root{
  --bg:#f5f3ee; --panel:#fffdf8; --ink:#1e2523; --muted:#6b7470; --line:#dcd8cd;
  --teal:#166b5f; --teal-soft:#e2efec; --amber:#a86412; --amber-soft:#f7ead6;
  --red:#a3291c; --red-soft:#f7e2de; --gray:#6b7280; --gray-soft:#ecebe7;
  --blue:#2b5f8a; --blue-soft:#e3edf5;
  --shadow:0 10px 30px rgba(34,42,38,.08);
  --radius:14px;
}
*{box-sizing:border-box}
html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.6 "Noto Sans SC","PingFang SC","Microsoft YaHei",system-ui,-apple-system,"Segoe UI",sans-serif}
a{color:var(--teal);text-decoration:none}
a:hover{text-decoration:underline}
.wrap{max-width:1320px;margin:0 auto;padding:0 22px 64px}
header.hero{padding:46px 0 26px;border-bottom:1px solid var(--line);margin-bottom:26px}
.eyebrow{font:600 12px/1.4 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;letter-spacing:.14em;text-transform:uppercase;color:var(--teal)}
h1{font-size:clamp(28px,4vw,46px);line-height:1.12;margin:10px 0 12px;letter-spacing:-.02em}
.lede{max-width:900px;color:#3e4743;font-size:16px;margin:0}
.lede code{background:#ece9df;padding:2px 6px;border-radius:6px;font-size:13px}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:24px 0 0}
.stat{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);padding:14px 16px;box-shadow:var(--shadow)}
.stat .num{font:700 24px/1.15 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;letter-spacing:-.03em}
.stat .lab{color:var(--muted);font-size:12px;margin-top:4px}
.stat.hot .num{color:var(--amber)}
.stat.miss .num{color:var(--red)}
.alert{display:flex;gap:14px;align-items:flex-start;background:var(--red-soft);border:1px solid #e6b6ad;border-left:5px solid var(--red);border-radius:12px;padding:16px 18px;margin:22px 0}
.alert .ico{font:700 16px/1.4 ui-monospace,monospace;color:var(--red)}
.alert h3{margin:0 0 4px;font-size:15px}
.alert p{margin:2px 0;font-size:14px;color:#4a3632}
.alert code{background:#f2d2cb;padding:1px 5px;border-radius:5px}
section{margin:34px 0 0}
.sec-head{display:flex;align-items:baseline;gap:12px;flex-wrap:wrap;margin-bottom:12px}
h2{font-size:21px;margin:0;letter-spacing:-.01em}
.sec-head .sub{color:var(--muted);font-size:13px}
.lineage{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);padding:8px 18px;box-shadow:var(--shadow)}
.line-row{display:grid;grid-template-columns:92px 1fr;gap:14px;align-items:center;padding:12px 0;border-bottom:1px dashed var(--line)}
.line-row:last-child{border-bottom:0}
.line-label{font-weight:700;font-size:13px}
.line-label small{display:block;color:var(--muted);font-weight:400;font-size:11px;margin-top:2px}
.nodes{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.node{display:inline-flex;align-items:center;gap:7px;border:1px solid var(--line);background:#fff;border-radius:999px;padding:6px 11px;cursor:pointer;font-size:12.5px;line-height:1.25;transition:.15s;max-width:100%}
.node:hover{border-color:var(--teal);box-shadow:0 2px 8px rgba(22,107,95,.14);transform:translateY(-1px)}
.node .dot{width:7px;height:7px;border-radius:50%;background:var(--gray);flex:0 0 auto}
.node.active .dot{background:var(--teal)}
.node.archived .dot{background:var(--gray)}
.node.temp .dot{background:var(--amber)}
.node.deprecated .dot{background:var(--red)}
.node.missing{border-style:dashed;border-color:#d9a49a;background:#fdf1ee}
.node.missing .dot{background:var(--red)}
.node .nid{font:600 10.5px/1 ui-monospace,monospace;color:var(--muted)}
.arrow{color:#a6aea9;font-size:16px;flex:0 0 auto}
.cat-grid{display:grid;grid-template-columns:repeat(8,1fr);gap:10px}
.cat-card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:12px 13px}
.cat-card .n{font:700 20px/1.2 ui-monospace,monospace}
.cat-card .t{font-size:12.5px;font-weight:600;margin-top:3px}
.cat-card .b{font-size:11px;color:var(--muted);margin-top:2px}
.toolbar{position:sticky;top:0;z-index:20;display:flex;gap:10px;align-items:center;flex-wrap:wrap;background:rgba(245,243,238,.94);backdrop-filter:blur(6px);border:1px solid var(--line);border-radius:12px;padding:10px;margin:12px 0 0;box-shadow:0 4px 14px rgba(34,42,38,.05)}
.toolbar input[type=search]{flex:1 1 260px;min-width:180px;border:1px solid var(--line);background:#fff;border-radius:9px;padding:9px 11px;font:inherit;font-size:14px;outline:none}
.toolbar input[type=search]:focus{border-color:var(--teal);box-shadow:0 0 0 3px var(--teal-soft)}
.toolbar select{border:1px solid var(--line);background:#fff;border-radius:9px;padding:9px 10px;font:inherit;font-size:13px;outline:none}
.toolbar label.chk{display:inline-flex;gap:7px;align-items:center;font-size:13px;color:#3e4743;user-select:none;cursor:pointer}
.toolbar .count{margin-left:auto;font:600 12px/1 ui-monospace,monospace;color:var(--muted);white-space:nowrap}
.table-wrap{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);overflow:auto;max-height:74vh;box-shadow:var(--shadow);margin-top:12px}
table{border-collapse:separate;border-spacing:0;width:100%;min-width:1080px;font-size:13px}
thead th{position:sticky;top:0;z-index:2;background:#eeece5;text-align:left;font:600 11.5px/1.3 ui-monospace,monospace;letter-spacing:.04em;color:#4e5753;padding:10px 12px;border-bottom:1px solid var(--line);white-space:nowrap}
tbody td{padding:10px 12px;border-bottom:1px solid #e9e6dd;vertical-align:top}
tbody tr{cursor:pointer}
tbody tr:hover{background:#f0f6f3}
tbody tr.missing-row{background:#fdf1ee}
tbody tr.missing-row:hover{background:#fbe7e2}
.id{font:600 11.5px/1.4 ui-monospace,monospace;color:var(--teal);white-space:nowrap}
.path{font:12px/1.45 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;color:#28322e;word-break:break-all}
.purpose{color:#4e5753;max-width:360px;min-width:220px}
.pill{display:inline-block;border-radius:999px;padding:2px 8px;font-size:11px;font-weight:600;white-space:nowrap;border:1px solid transparent}
.pill.active{background:var(--teal-soft);color:var(--teal);border-color:#bcd8d2}
.pill.archived{background:var(--gray-soft);color:#555f5b}
.pill.temp{background:var(--amber-soft);color:var(--amber);border-color:#e7cba4}
.pill.deprecated{background:var(--red-soft);color:var(--red);border-color:#e3b3a9}
.pill.missing{background:#f6d8d2;color:var(--red);border-color:#dfa89c}
.pill.env{background:var(--blue-soft);color:var(--blue)}
.mono{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:11.5px;color:var(--muted);white-space:nowrap}
.size{white-space:nowrap;font-variant-numeric:tabular-nums}
footer{margin-top:38px;padding-top:18px;border-top:1px solid var(--line);color:var(--muted);font-size:12px;display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap}
.drawer{position:fixed;inset:0;z-index:50;display:none}
.drawer.open{display:block}
.drawer .mask{position:absolute;inset:0;background:rgba(20,28,25,.38);backdrop-filter:blur(2px)}
.drawer .panel{position:absolute;right:0;top:0;bottom:0;width:min(560px,94vw);background:var(--panel);box-shadow:-18px 0 50px rgba(20,28,25,.18);padding:24px 26px 40px;overflow:auto;animation:slidein .18s ease-out}
@keyframes slidein{from{transform:translateX(24px);opacity:.6}to{transform:none;opacity:1}}
.drawer .close{position:sticky;top:0;float:right;border:0;background:#ece9df;color:#39423e;width:32px;height:32px;border-radius:50%;font-size:18px;cursor:pointer;line-height:1}
.drawer .close:hover{background:#e0dccf}
.d-id{font:700 12px/1.4 ui-monospace,monospace;color:var(--teal);letter-spacing:.06em}
.d-title{font-size:22px;line-height:1.25;margin:6px 26px 4px 0;letter-spacing:-.01em}
.d-path{font:12px/1.55 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;color:#4b5550;word-break:break-all;background:#f0eee7;border:1px solid #e2ded2;border-radius:8px;padding:9px 11px;margin:12px 0}
.d-purpose{font-size:15px;color:#2c3531;margin:14px 0}
.d-grid{display:grid;grid-template-columns:110px 1fr;gap:8px 12px;margin:16px 0;font-size:13px}
.d-grid dt{color:var(--muted)}
.d-grid dd{margin:0;word-break:break-word}
.d-sec{margin:18px 0 0}
.d-sec h4{font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:var(--muted);margin:0 0 7px}
.d-sec p{margin:0;font-size:13.5px;color:#3c4541}
.chips{display:flex;gap:6px;flex-wrap:wrap}
.chip{display:inline-flex;align-items:center;gap:5px;border:1px solid #cfd8d3;background:#fff;border-radius:999px;padding:4px 9px;font:600 11px/1.2 ui-monospace,monospace;color:var(--teal);cursor:pointer}
.chip:hover{background:var(--teal-soft)}
.empty{color:#8a938e;font-size:12px}
.note{white-space:pre-wrap}
@media(max-width:1000px){
  .stats{grid-template-columns:repeat(3,1fr)}
  .cat-grid{grid-template-columns:repeat(4,1fr)}
}
@media(max-width:680px){
  .wrap{padding:0 14px 44px}
  .stats{grid-template-columns:repeat(2,1fr)}
  .cat-grid{grid-template-columns:repeat(2,1fr)}
  .line-row{grid-template-columns:1fr;gap:6px}
  .toolbar .count{width:100%;margin-left:0}
  .purpose{display:none}
  table{min-width:860px}
}
</style>
</head>
<body>
<div class="wrap">
<header class="hero">
  <div class="eyebrow">langlab · 文件治理 v0.1</div>
  <h1>langlab 文件台账</h1>
  <p class="lede">以 <code>MANIFEST.yaml</code> 为唯一事实源，盘点 Segment 01 媒体文件与 langlab 平台文档、数据库、API、可视化交付物、证据与临时文件。当前路径保持不变，<strong>本次治理未删除、移动或覆盖任何既有文件</strong>。</p>
  <div class="stats" id="stats"></div>
</header>

<div class="alert">
  <div class="ico">!</div>
  <div>
    <h3>完整原视频已删除，影像证据不可本地重建</h3>
    <p><code>src/video_raw.m4s</code>（原 20,012,193 B）在 2026-12-06 的全量检查中不存在；仅存 <code>src/audio_raw.m4s</code> 与临时 <code>work/proto_media.mp4</code>。</p>
    <p>90 张烧录字幕截图、关键帧与临时 MP4 无法再从本地原视频重建；截图类证据应优先归档。临时 MP4 已标记 <strong>temp / pending-delete</strong>，但尚未删除。</p>
  </div>
</div>

<section>
  <div class="sec-head"><h2>派生谱系</h2><span class="sub">点击节点查看文件详情</span></div>
  <div class="lineage" id="lineage"></div>
</section>

<section>
  <div class="sec-head"><h2>分类概览</h2><span class="sub" id="scope-sub"></span></div>
  <div class="cat-grid" id="cats"></div>
</section>

<section>
  <div class="sec-head"><h2>逐文件台账</h2><span class="sub" id="row-sub">含 1 条缺失记录；默认显示媒体项目与平台文件</span></div>
  <div class="toolbar">
    <input type="search" id="q" placeholder="搜索 ID、路径、用途、备注…" autocomplete="off">
    <select id="fcat"><option value="">全部类别</option></select>
    <select id="fstatus"><option value="">全部状态</option></select>
    <select id="fscope">
      <option value="">媒体项目 + 平台文件</option>
      <option value="project">仅媒体项目</option>
      <option value="platform">仅平台文件</option>
      <option value="all">全部（含环境缓存）</option>
      <option value="environment">仅环境缓存</option>
    </select>
    <label class="chk"><input type="checkbox" id="ftemp"> 仅看临时/待处理</label>
    <span class="count" id="count"></span>
  </div>
  <div class="table-wrap">
    <table>
      <thead><tr>
        <th>ID</th><th>当前路径</th><th>用途</th><th>格式</th><th>大小</th><th>状态</th><th>保留</th><th>可重建</th><th>MD5</th>
      </tr></thead>
      <tbody id="rows"></tbody>
    </table>
  </div>
</section>

<footer>
  <div>数据源 <code>MANIFEST.yaml</code> · md5 <span id="mhash"></span> · 生成于 <span id="gen"></span></div>
  <div><a href="MANIFEST.md">MANIFEST.md</a> · <a href="docs/file-lifecycle.md">治理规则</a> · <a href="docs/adr/0001-file-governance.md">决策记录</a></div>
</footer>
</div>

<div class="drawer" id="drawer" aria-hidden="true">
  <div class="mask" data-close="1"></div>
  <aside class="panel" role="dialog" aria-modal="true" aria-labelledby="d-title">
    <button class="close" data-close="1" aria-label="关闭">×</button>
    <div id="d-content"></div>
  </aside>
</div>

<script>
const DATA = __DATA__;
const STATS = __STATS__;
const L = DATA.labels;
const $ = (s, r) => (r || document).querySelector(s);
const byId = {};
DATA.files.forEach(f => byId[f.id] = f);
DATA.missing.forEach(f => byId[f.id] = f);
const allRows = DATA.files.concat(DATA.missing);

function esc(s){return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function fmtBytes(n){
  if(n == null) return '—';
  const u = ['B','KiB','MiB','GiB','TiB']; let v = Number(n);
  for(let i=0;i<u.length;i++){ if(v < 1024 || i === u.length-1){ if(i===0) return Math.round(v)+' '+u[i]; return (i>=3? v.toFixed(2): v.toFixed(1))+' '+u[i]; } v/=1024; }
  return String(n);
}
function shortHash(f){ if(!f.checksum) return '—'; return f.checksum.replace('md5:','').slice(0,12); }
function relPath(f){ const p=f.path||''; for(const m of ['/media-lab/','/langlab/']){ const i=p.indexOf(m); if(i>=0) return p.slice(i+m.length); } return p; }
function statusPill(s){ return '<span class="pill ' + esc(s) + '">' + esc(L.status[s]||s) + '</span>'; }

function renderStats(){
  const items = [
    ['总文件', STATS.total, '含模型缓存 ' + STATS.env + ' 项'],
    ['媒体项目', STATS.project, fmtBytes(STATS.project_bytes)],
    ['平台文件', STATS.platform, fmtBytes(STATS.platform_bytes)],
    ['环境缓存', STATS.env, fmtBytes(STATS.env_bytes)],
    ['使用中', STATS.active, '媒体 ' + STATS.active_project + ' · 平台 ' + STATS.active_platform],
    ['临时/待处理', STATS.temp, fmtBytes(STATS.temp_bytes)],
    ['缺失记录', 1, '视频流已删除'],
  ];
  $('#stats').innerHTML = items.map(([lab,num,sub],i) =>
    '<div class="stat ' + (i===5?'hot':'') + (i===6?'miss':'') + '"><div class="num">' + esc(num) + '</div><div class="lab">' + esc(lab) + ' · ' + esc(sub) + '</div></div>'
  ).join('');
}

function renderLineage(){
  $('#lineage').innerHTML = DATA.lineages.map(row => {
    const nodes = row.nodes.map(id => {
      const f = byId[id]; if(!f) return '';
      const cls = f.status === 'missing' ? 'missing' : (f.status || 'active');
      return '<button class="node ' + esc(cls) + '" data-id="' + esc(id) + '" title="' + esc(f.purpose||'') + '">' +
        '<span class="dot"></span><span>' + esc(rootName(f)) + '</span><span class="nid">' + esc(id) + '</span></button>';
    }).join('<span class="arrow">→</span>');
    return '<div class="line-row"><div class="line-label">' + esc(row.label) + '<small>' + esc(row.hint) + '</small></div><div class="nodes">' + nodes + '</div></div>';
  }).join('');
}

function rootName(f){
  let p = relPath(f).split('/').pop();
  if(f.status === 'missing' && p === 'video_raw.m4s') return '原视频（已删除）';
  return p;
}

function renderCats(){
  const cats = ['source','intermediate','final','evidence','doc','script','temp','environment'];
  $('#cats').innerHTML = cats.map(c => {
    const fs = allRows.filter(f => f.category === c && (c === 'environment' ? true : f.status !== 'missing'));
    const bytes = fs.reduce((a,f) => a + (f.size_bytes||0), 0);
    return '<div class="cat-card"><div class="n">' + fs.length + '</div><div class="t">' + esc(L.cat[c]) + '</div><div class="b">' + fmtBytes(bytes) + '</div></div>';
  }).join('');
}

function initFilters(){
  const cats = [...new Set(allRows.map(f => f.category))];
  $('#fcat').innerHTML = '<option value="">全部类别</option>' + cats.map(c => '<option value="' + esc(c) + '">' + esc(L.cat[c]||c) + '</option>').join('');
  const sts = [...new Set(allRows.map(f => f.status))];
  $('#fstatus').innerHTML = '<option value="">全部状态</option>' + sts.map(s => '<option value="' + esc(s) + '">' + esc(L.status[s]||s) + '</option>').join('');
}

function currentRows(){
  const q = $('#q').value.trim().toLowerCase();
  const cat = $('#fcat').value;
  const st = $('#fstatus').value;
  const scope = $('#fscope').value;
  const onlyTemp = $('#ftemp').checked;
  return allRows.filter(f => {
    if(scope === 'environment'){ if(f.scope !== 'environment') return false; }
    else if(scope === 'all'){ /* keep all */ }
    else if(scope === 'project'){ if(f.scope !== 'project') return false; }
    else if(scope === 'platform'){ if(f.scope !== 'platform') return false; }
    else if(f.scope === 'environment') return false;
    if(cat && f.category !== cat) return false;
    if(st && f.status !== st) return false;
    if(onlyTemp && !['temp','deprecated','missing'].includes(f.status)) return false;
    if(q){
      const hay = [f.id, f.path, f.purpose, f.notes, f.source, f.future_path, f.format, f.version, f.rebuild_note].join(' ').toLowerCase();
      if(!hay.includes(q)) return false;
    }
    return true;
  });
}

function renderRows(){
  const rows = currentRows();
  $('#count').textContent = '显示 ' + rows.length + ' / ' + allRows.length + ' 条';
  $('#rows').innerHTML = rows.map(f => {
    const isMissing = f.status === 'missing';
    const cls = isMissing ? 'missing-row' : '';
    return '<tr class="' + cls + '" data-id="' + esc(f.id) + '">' +
      '<td><span class="id">' + esc(f.id) + '</span></td>' +
      '<td><div class="path">' + esc(relPath(f)) + '</div></td>' +
      '<td class="purpose">' + esc(f.purpose||'') + '</td>' +
      '<td>' + esc(f.format||f.fmt||'') + '</td>' +
      '<td class="size">' + fmtBytes(f.size_bytes) + '</td>' +
      '<td>' + statusPill(f.status) + '</td>' +
      '<td>' + esc(L.ret[f.retention]||f.retention||'') + '</td>' +
      '<td>' + esc(L.rebuild[f.rebuildable]||f.rebuildable||'—') + '</td>' +
      '<td><span class="mono">' + esc(shortHash(f)) + '</span></td>' +
    '</tr>';
  }).join('');
  if(!rows.length) $('#rows').innerHTML = '<tr><td colspan="9" class="empty">没有匹配的文件。</td></tr>';
}

function chips(ids){
  if(!ids || !ids.length) return '<span class="empty">无</span>';
  return '<div class="chips">' + ids.map(id => {
    const f = byId[id];
    return '<button class="chip" data-id="' + esc(id) + '">' + esc(id) + (f ? ' · ' + esc(rootName(f)) : '') + '</button>';
  }).join('') + '</div>';
}

function detail(id){
  const f = byId[id]; if(!f) return;
  const isMissing = f.status === 'missing';
  const rows = [
    ['类别', (L.cat[f.category]||f.category||'') + (f.scope === 'environment' ? ' · 环境' : '')],
    ['格式 / 版本', (f.format||f.fmt||'—') + ' · ' + (f.version||'—')],
    ['大小', fmtBytes(f.size_bytes) + (f.former_size_bytes ? '（原 ' + fmtBytes(f.former_size_bytes) + '）' : '')],
    ['状态', statusPill(f.status)],
    ['保留策略', (L.ret[f.retention]||f.retention||'—')],
    ['可重建性', (L.rebuild[f.rebuildable]||f.rebuildable||'—') + (f.rebuild_note ? ' · ' + f.rebuild_note : '')],
    ['删除条件', f.delete_when||'—'],
    ['负责人', f.owner||'langlab'],
  ];
  const html = '<div class="d-id">' + esc(f.id) + ' · ' + esc(f.scope === 'environment' ? '环境缓存' : (f.scope === 'platform' ? '平台文件' : '媒体项目')) + '</div>' +
    '<h3 class="d-title" id="d-title">' + esc(rootName(f)) + '</h3>' +
    '<div class="d-path">' + esc(f.path||'') + '</div>' +
    '<p class="d-purpose">' + esc(f.purpose||'') + '</p>' +
    '<dl class="d-grid">' + rows.map(([k,v]) => '<dt>' + esc(k) + '</dt><dd>' + (k==='状态' ? v : esc(v)) + '</dd>').join('') + '</dl>' +
    (f.future_path ? '<div class="d-sec"><h4>未来规范路径</h4><p class="mono">' + esc(f.future_path) + '</p></div>' : '<div class="d-sec"><h4>未来规范路径</h4><p class="empty">' + (f.scope === 'environment' ? '环境缓存，不迁移；可由上游重新下载' : '临时文件不进入规范结构') + '</p></div>') +
    '<div class="d-sec"><h4>来源</h4><p>' + esc(f.source||'—') + '</p></div>' +
    (isMissing && f.evidence ? '<div class="d-sec"><h4>缺失证据</h4><p>' + esc(f.evidence) + '</p></div>' : '') +
    (isMissing && f.impact ? '<div class="d-sec"><h4>影响</h4><p>' + esc(f.impact) + '</p></div>' : '') +
    '<div class="d-sec"><h4>上游 derived_from</h4>' + chips(f.derived_from) + '</div>' +
    '<div class="d-sec"><h4>下游 used_by</h4>' + chips(f.used_by) + '</div>' +
    '<div class="d-sec"><h4>校验和</h4><p class="mono">' + esc(f.checksum||'null（文件缺失）') + '</p></div>' +
    '<div class="d-sec"><h4>备注</h4><p class="note">' + esc(f.notes||'—') + '</p></div>';
  $('#d-content').innerHTML = html;
  $('#drawer').classList.add('open');
  $('#drawer').setAttribute('aria-hidden','false');
  document.body.style.overflow = 'hidden';
  $('#d-content').querySelectorAll('.chip').forEach(b => b.addEventListener('click', () => detail(b.dataset.id)));
}

function closeDrawer(){
  $('#drawer').classList.remove('open');
  $('#drawer').setAttribute('aria-hidden','true');
  document.body.style.overflow = '';
}

function bind(){
  $('#q').addEventListener('input', renderRows);
  $('#fcat').addEventListener('change', renderRows);
  $('#fstatus').addEventListener('change', renderRows);
  $('#fscope').addEventListener('change', renderRows);
  $('#ftemp').addEventListener('change', renderRows);
  $('#rows').addEventListener('click', e => {
    const tr = e.target.closest('tr[data-id]'); if(tr) detail(tr.dataset.id);
  });
  $('#lineage').addEventListener('click', e => {
    const n = e.target.closest('[data-id]'); if(n) detail(n.dataset.id);
  });
  $('#drawer').addEventListener('click', e => { if(e.target.dataset.close) closeDrawer(); });
  document.addEventListener('keydown', e => { if(e.key === 'Escape') closeDrawer(); });
}

renderStats();
renderLineage();
renderCats();
initFilters();
bind();
renderRows();
$('#scope-sub').textContent = '媒体项目 ' + STATS.project + ' 项 · 平台文件 ' + STATS.platform + ' 项 · 环境缓存 ' + STATS.env + ' 项';
$('#row-sub').textContent = '含 1 条缺失记录；默认显示媒体项目与平台文件';
$('#mhash').textContent = DATA.manifest_md5.slice(0,12);
$('#gen').textContent = DATA.generated_at;
</script>
</body>
</html>
"""


def main() -> None:
    doc = load()
    md = build_markdown(doc)
    OUT_MD.write_text(md, encoding="utf-8")
    manifest_md5 = md5_file(MANIFEST)
    html_text = build_html(doc, manifest_md5)
    OUT_HTML.write_text(html_text, encoding="utf-8")
    print(f"wrote {OUT_MD} ({OUT_MD.stat().st_size:,} B)")
    print(f"wrote {OUT_HTML} ({OUT_HTML.stat().st_size:,} B)")
    print(f"files={len(doc['files'])} missing={len(doc.get('missing', []))}")


if __name__ == "__main__":
    main()
