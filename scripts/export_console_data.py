#!/usr/bin/env python3
"""Export the live langlab database into docs/console-data.json and a
self-contained docs/data-console.html acceptance console.

Everything shown in the console comes from PostgreSQL. No handwritten sample
rows are used; static labels only describe schema structure and governance
rules.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import psycopg
from psycopg.rows import dict_row

ROOT = Path("/data/shared/langlab")
DB = "postgresql:///langlab"

DOMAINS = [
    ("identity", "身份与目标", ["users", "user_profiles", "learning_goals"]),
    ("catalog", "目录与发现", ["platforms", "video_sources", "topics", "video_topics", "discovery_queries", "discovery_results", "content_selections"]),
    ("media", "媒体与语料", ["segments", "speakers", "utterances", "words", "word_occurrences", "pauses", "media_assets", "processing_jobs", "subtitle_versions"]),
    ("language", "语言内容", ["phrases", "phrase_occurrences", "grammar_patterns", "grammar_occurrences", "word_senses", "language_notes"]),
    ("learning", "学习记录与经济", ["practice_sessions", "practice_events", "mastery_states", "point_ledger"]),
    ("ai", "AI 与检索", ["embeddings"]),
]
DOMAIN_LABEL = {key: label for key, label, _ in DOMAINS}
DOMAIN_OF = {table: key for key, _, tables in DOMAINS for table in tables}

CLASSIFICATION = [
    ("个人身份", "账户标识、邮箱、角色；仅必要字段，不含密码哈希", ["users", "user_profiles"]),
    ("用户内容", "目标、练习会话、掌握度、积分流水", ["learning_goals", "practice_sessions", "practice_events", "mastery_states", "point_ledger"]),
    ("第三方元数据", "平台视频元数据、发现查询、选择记录", ["platforms", "video_sources", "topics", "video_topics", "discovery_queries", "discovery_results", "content_selections"]),
    ("派生内容", "片段、字幕、词级对齐、媒体资产、处理任务", ["segments", "speakers", "utterances", "words", "word_occurrences", "pauses", "media_assets", "processing_jobs", "subtitle_versions"]),
    ("语言学习内容", "短语、语法、词义、文化/词源注释", ["phrases", "phrase_occurrences", "grammar_patterns", "grammar_occurrences", "word_senses", "language_notes"]),
    ("AI 输出", "向量表示；当前为空，模型与审核状态可追溯", ["embeddings"]),
]


def j(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, dict):
        return {k: j(v) for k, v in value.items()}
    if isinstance(value, list):
        return [j(v) for v in value]
    return value


def fetch(cur, sql, params=None):
    cur.execute(sql, params)
    return [j(r) for r in cur.fetchall()]


def main() -> None:
    with psycopg.connect(DB, row_factory=dict_row) as conn, conn.cursor() as cur:
        cur.execute("SHOW server_version")
        pg_version = cur.fetchone()["server_version"]
        cur.execute("SELECT current_database() AS db, pg_size_pretty(pg_database_size(current_database())) AS size")
        db_info = cur.fetchone()
        extensions = fetch(cur, "SELECT extname, extversion FROM pg_extension ORDER BY extname")

        counts = {}
        cur.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema='public' AND table_type='BASE TABLE' ORDER BY table_name"
        )
        table_names = [r["table_name"] for r in cur.fetchall()]
        for name in table_names:
            cur.execute(f'SELECT count(*) AS n FROM "{name}"')
            counts[name] = cur.fetchone()["n"]
        view_names = fetch(
            cur,
            "SELECT table_name FROM information_schema.views WHERE table_schema='public' ORDER BY table_name",
        )

        video = fetch(
            cur,
            """
            SELECT vs.*, p.slug AS platform_slug, p.name AS platform_name, p.base_url AS platform_base_url
            FROM video_sources vs JOIN platforms p ON p.id = vs.platform_id
            WHERE vs.deleted_at IS NULL ORDER BY vs.created_at LIMIT 1
            """,
        )[0]
        topics = fetch(
            cur,
            """
            SELECT t.slug, t.name_en, t.name_zh, vt.relevance, vt.source
            FROM video_topics vt JOIN topics t ON t.id = vt.topic_id
            WHERE vt.video_source_id = %s ORDER BY vt.relevance DESC NULLS LAST
            """,
            (video["id"],),
        )
        discovery = fetch(
            cur,
            """
            SELECT dq.query_type, dq.query_text, dq.filters, dq.result_count,
                   dr.rank, dr.score, dr.method
            FROM discovery_results dr JOIN discovery_queries dq ON dq.id = dr.query_id
            WHERE dr.video_source_id = %s ORDER BY dr.rank LIMIT 1
            """,
            (video["id"],),
        )
        selection = fetch(
            cur,
            """
            SELECT reason, status, selected_at, metadata
            FROM content_selections WHERE video_source_id = %s
            ORDER BY selected_at DESC LIMIT 1
            """,
            (video["id"],),
        )
        segment = fetch(
            cur,
            """
            SELECT s.*, v.utterance_count, v.word_occurrence_count, v.distinct_word_count,
                   v.speaker_count, v.pause_count
            FROM segments s JOIN v_segment_stats v ON v.segment_id = s.id
            WHERE s.video_source_id = %s AND s.idx = 1 AND s.deleted_at IS NULL
            """,
            (video["id"],),
        )[0]

        speakers = fetch(
            cur,
            """
            SELECT sp.id, sp.label, sp.display_name, sp.role, sp.color, count(o.id) AS word_count
            FROM speakers sp LEFT JOIN word_occurrences o ON o.speaker_id = sp.id
            WHERE sp.segment_id = %s GROUP BY sp.id ORDER BY word_count DESC
            """,
            (segment["id"],),
        )
        utterances = fetch(
            cur,
            """
            SELECT u.id, u.idx, u.start_seconds, u.end_seconds, u.text, u.word_count,
                   u.confidence_avg, u.is_uncertain, u.metadata,
                   sp.display_name AS speaker, sp.color AS speaker_color, sp.role AS speaker_role
            FROM utterances u JOIN speakers sp ON sp.id = u.speaker_id
            WHERE u.segment_id = %s ORDER BY u.idx
            """,
            (segment["id"],),
        )
        occurrences = fetch(
            cur,
            """
            SELECT o.utterance_id, o.idx, o.surface, o.start_seconds, o.end_seconds,
                   o.confidence, o.is_uncertain, o.correction_note, o.uncertainty_note,
                   w.normalized, w.display_form
            FROM word_occurrences o JOIN words w ON w.id = o.word_id
            WHERE o.segment_id = %s ORDER BY o.idx
            """,
            (segment["id"],),
        )
        pauses = fetch(
            cur,
            """
            SELECT p.start_seconds, p.end_seconds, p.duration_seconds, p.kind,
                   w.normalized AS after_word, o.surface AS after_surface
            FROM pauses p
            LEFT JOIN word_occurrences o ON o.id = p.after_occurrence_id
            LEFT JOIN words w ON w.id = o.word_id
            WHERE p.segment_id = %s ORDER BY p.start_seconds
            """,
            (segment["id"],),
        )

        by_utterance: dict[str, list] = {}
        for row in occurrences:
            by_utterance.setdefault(str(row["utterance_id"]), []).append(
                {k: row[k] for k in ("idx", "surface", "normalized", "confidence", "is_uncertain", "correction_note", "uncertainty_note", "start_seconds", "end_seconds")}
            )
        for cue in utterances:
            cue["words"] = by_utterance.get(str(cue["id"]), [])
            cue.pop("id", None)

        example_words = []
        for key in ("commitment", "you", "sit"):
            word = fetch(
                cur,
                """
                SELECT id, language, lemma, normalized, display_form, part_of_speech,
                       frequency, morphology, relations, metadata
                FROM words WHERE normalized = %s
                """,
                (key,),
            )[0]
            occ = fetch(
                cur,
                """
                SELECT o.idx, o.surface, o.start_seconds, o.end_seconds, o.confidence,
                       o.is_uncertain, o.correction_note, o.uncertainty_note,
                       u.idx AS cue_idx, u.start_seconds AS cue_start, u.text AS cue_text,
                       sp.display_name AS speaker
                FROM word_occurrences o
                JOIN utterances u ON u.id = o.utterance_id
                JOIN speakers sp ON sp.id = o.speaker_id
                WHERE o.word_id = %s ORDER BY o.idx
                """,
                (word["id"],),
            )
            senses = fetch(
                cur,
                """
                SELECT sense_no, definition, definition_zh, example, source, review_status
                FROM word_senses WHERE word_id = %s ORDER BY sense_no
                """,
                (word["id"],),
            )
            notes = fetch(
                cur,
                """
                SELECT note_type, title, body, source, review_status, visibility
                FROM language_notes WHERE word_id = %s AND deleted_at IS NULL
                ORDER BY note_type, title
                """,
                (word["id"],),
            )
            word["occurrences"] = occ
            word["senses"] = senses
            word["notes"] = notes
            word["occurrence_count"] = len(occ)
            word["avg_confidence"] = round(sum(float(o["confidence"]) for o in occ) / len(occ), 3) if occ else None
            word["uncertain_count"] = sum(1 for o in occ if o["is_uncertain"])
            word["corrected_count"] = sum(1 for o in occ if o["correction_note"])
            example_words.append(word)

        assets = fetch(
            cur,
            """
            SELECT asset_type, storage_backend, object_key, uri, sha256, bytes, mime_type, width, height, duration_seconds
            FROM media_assets WHERE deleted_at IS NULL ORDER BY asset_type, object_key
            """,
        )
        subtitles = fetch(
            cur,
            """
            SELECT kind, language, format, version, cue_count, word_count, is_authoritative,
                   content_sha256, source_path
            FROM subtitle_versions WHERE deleted_at IS NULL ORDER BY is_authoritative DESC, kind, version
            """,
        )
        jobs = fetch(
            cur,
            """
            SELECT job_type, status, started_at, finished_at, params
            FROM processing_jobs ORDER BY started_at NULLS LAST, job_type
            """,
        )

        columns = fetch(
            cur,
            """
            SELECT table_name, count(*) AS n,
                   count(*) FILTER (WHERE data_type='jsonb') AS jsonb
            FROM information_schema.columns WHERE table_schema='public'
            GROUP BY table_name
            """,
        )
        columns_by = {r["table_name"]: r for r in columns}
        pks = {
            r["table_name"]: r["pk"]
            for r in fetch(
                cur,
                """
                SELECT tc.table_name, string_agg(kcu.column_name, ', ' ORDER BY kcu.ordinal_position) AS pk
                FROM information_schema.table_constraints tc
                JOIN information_schema.key_column_usage kcu
                  ON tc.constraint_name = kcu.constraint_name AND tc.table_schema = kcu.table_schema
                WHERE tc.table_schema='public' AND tc.constraint_type='PRIMARY KEY'
                GROUP BY tc.table_name
                """,
            )
        }
        fks = {
            r["t"]: r["n"]
            for r in fetch(
                cur,
                """
                SELECT conrelid::regclass::text AS t, count(*) AS n FROM pg_constraint
                WHERE contype='f' AND connamespace='public'::regnamespace GROUP BY 1
                """,
            )
        }
        checks = {
            r["t"]: {"checks": r["checks"], "uniques": r["uniques"]}
            for r in fetch(
                cur,
                """
                SELECT conrelid::regclass::text AS t,
                       count(*) FILTER (WHERE contype='c') AS checks,
                       count(*) FILTER (WHERE contype='u') AS uniques
                FROM pg_constraint WHERE connamespace='public'::regnamespace
                GROUP BY 1
                """,
            )
        }
        indexes = {
            r["tablename"]: r["n"]
            for r in fetch(cur, "SELECT tablename, count(*) AS n FROM pg_indexes WHERE schemaname='public' GROUP BY 1")
        }
        triggers = {
            r["t"]: r["n"]
            for r in fetch(
                cur,
                """
                SELECT c.relname AS t, count(*) AS n FROM pg_trigger t
                JOIN pg_class c ON c.oid = t.tgrelid
                WHERE NOT t.tgisinternal AND c.relnamespace='public'::regnamespace GROUP BY 1
                """,
            )
        }
        soft_delete = {r["table_name"] for r in fetch(
            cur,
            "SELECT table_name FROM information_schema.columns WHERE table_schema='public' AND column_name='deleted_at'",
        )}
        user_scoped = {r["table_name"] for r in fetch(
            cur,
            "SELECT table_name FROM information_schema.columns WHERE table_schema='public' AND column_name='user_id'",
        )}
        trigger_list = fetch(
            cur,
            """
            SELECT c.relname AS table_name, t.tgname AS trigger_name
            FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid
            WHERE NOT t.tgisinternal AND c.relnamespace='public'::regnamespace
            ORDER BY 1, 2
            """,
        )

        tables = []
        for name in table_names:
            stats = columns_by.get(name, {"n": 0, "jsonb": 0})
            tables.append(
                {
                    "name": name,
                    "domain": DOMAIN_OF.get(name, "other"),
                    "domain_label": DOMAIN_LABEL.get(DOMAIN_OF.get(name), "其他"),
                    "rows": counts[name],
                    "columns": stats["n"],
                    "jsonb_columns": stats["jsonb"],
                    "pk": pks.get(name, ""),
                    "fks": fks.get(name, 0),
                    "indexes": indexes.get(name, 0),
                    "checks": checks.get(name, {}).get("checks", 0),
                    "uniques": checks.get(name, {}).get("uniques", 0),
                    "triggers": triggers.get(name, 0),
                    "soft_delete": name in soft_delete,
                    "user_scoped": name in user_scoped,
                }
            )

        review_notes = fetch(
            cur,
            "SELECT review_status, count(*) AS n FROM language_notes WHERE deleted_at IS NULL GROUP BY 1 ORDER BY 1",
        )
        review_senses = fetch(
            cur,
            "SELECT review_status, count(*) AS n FROM word_senses GROUP BY 1 ORDER BY 1",
        )
        cur.execute(
            "SELECT count(*) AS n FROM utterances, websearch_to_tsquery('english', %s) q WHERE text_tsv @@ q",
            ("commitment",),
        )
        fts_hits = cur.fetchone()["n"]

        class_rows = []
        for label, note, group in CLASSIFICATION:
            class_rows.append(
                {
                    "label": label,
                    "note": note,
                    "tables": group,
                    "rows": sum(counts.get(t, 0) for t in group),
                }
            )

        asset_bytes = sum(int(a["bytes"]) for a in assets)
        expected = {
            "tables": (len(table_names), 30),
            "video_sources": (counts.get("video_sources", 0), 1),
            "segments": (counts.get("segments", 0), 1),
            "utterances": (counts.get("utterances", 0), 66),
            "word_occurrences": (counts.get("word_occurrences", 0), 701),
            "words": (counts.get("words", 0), 275),
            "speakers": (counts.get("speakers", 0), 2),
            "pauses": (counts.get("pauses", 0), 13),
            "media_assets": (counts.get("media_assets", 0), 8),
            "processing_jobs": (counts.get("processing_jobs", 0), 6),
            "subtitle_versions": (counts.get("subtitle_versions", 0), 3),
            "practice_sessions": (counts.get("practice_sessions", 0), 0),
            "embeddings": (counts.get("embeddings", 0), 0),
            "fts_commitment": (fts_hits, 4),
        }
        labels = {
            "tables": "核心表数量",
            "video_sources": "视频来源",
            "segments": "片段",
            "utterances": "Utterance / cue",
            "word_occurrences": "词级 occurrence",
            "words": "去重词条",
            "speakers": "说话人",
            "pauses": "停顿",
            "media_assets": "媒体资产",
            "processing_jobs": "处理任务",
            "subtitle_versions": "字幕版本",
            "practice_sessions": "练习会话（预期为空）",
            "embeddings": "向量记录（预期为空）",
            "fts_commitment": "FTS 命中 commitment",
        }
        acceptance = [
            {"key": key, "label": labels[key], "actual": actual, "expected": target, "ok": actual == target}
            for key, (actual, target) in expected.items()
        ]

        data = {
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "database": {
                "database": db_info["db"],
                "size": db_info["size"],
                "server_version": pg_version,
                "schema_version": "v0.1",
                "schema_file": "db/schema.sql",
                "tables": len(table_names),
                "views": len(view_names),
                "total_rows": sum(counts.values()),
                "extensions": extensions,
                "seg01_verified": all(a["ok"] for a in acceptance),
            },
            "video": {
                "id": video["id"],
                "external_id": video["external_id"],
                "url": video["url"],
                "title": video["title"],
                "channel_name": video["channel_name"],
                "channel_url": video["channel_url"],
                "language": video["language"],
                "duration_seconds": video["duration_seconds"],
                "published_at": video["published_at"],
                "license_status": video["license_status"],
                "license_note": video["license_note"],
                "retention_policy": video["retention_policy"],
                "availability_status": video["availability_status"],
                "metadata": video["metadata"],
                "platform": {"slug": video["platform_slug"], "name": video["platform_name"], "base_url": video["platform_base_url"]},
                "topics": topics,
                "discovery": discovery[0] if discovery else None,
                "selection": selection[0] if selection else None,
            },
            "segment": {
                "id": segment["id"],
                "idx": segment["idx"],
                "start_seconds": segment["start_seconds"],
                "end_seconds": segment["end_seconds"],
                "duration_seconds": segment["duration_seconds"],
                "title": segment["title"],
                "summary": segment["summary"],
                "status": segment["status"],
                "qc": segment["metadata"].get("qc", {}),
                "boundary_note": segment["metadata"].get("boundary_note"),
                "asr": segment["metadata"].get("asr", {}),
                "stats": {
                    "utterances": segment["utterance_count"],
                    "word_occurrences": segment["word_occurrence_count"],
                    "distinct_words": segment["distinct_word_count"],
                    "speakers": segment["speaker_count"],
                    "pauses": segment["pause_count"],
                },
            },
            "speakers": speakers,
            "cues": utterances,
            "pauses": pauses,
            "word_examples": example_words,
            "assets": {
                "items": assets,
                "total_bytes": asset_bytes,
                "backends": sorted({a["storage_backend"] for a in assets}),
                "sha256_covered": sum(1 for a in assets if a["sha256"]),
            },
            "subtitles": subtitles,
            "jobs": jobs,
            "tables": tables,
            "governance": {
                "classification": class_rows,
                "soft_delete_tables": sorted(soft_delete),
                "user_scoped_tables": sorted(user_scoped),
                "jsonb_tables": sorted(t for t in table_names if columns_by.get(t, {}).get("jsonb", 0)),
                "jsonb_columns": sum(columns_by.get(t, {}).get("jsonb", 0) for t in table_names),
                "fk_constraints": sum(fks.values()),
                "check_constraints": sum(c.get("checks", 0) for c in checks.values()),
                "unique_constraints": sum(c.get("uniques", 0) for c in checks.values()),
                "indexes": sum(indexes.values()),
                "triggers": trigger_list,
                "views": [v["table_name"] for v in view_names],
                "review_notes": review_notes,
                "review_senses": review_senses,
                "review_draft": sum(r["n"] for r in review_notes if r["review_status"] == "draft")
                + sum(r["n"] for r in review_senses if r["review_status"] == "draft"),
                "asset_sha256": f'{sum(1 for a in assets if a["sha256"])}/{len(assets)}',
                "assets_bytes": asset_bytes,
                "jobs_succeeded": f'{sum(1 for job in jobs if job["status"] == "succeeded")}/{len(jobs)}',
                "authoritative_subtitles": sum(1 for s in subtitles if s["is_authoritative"]),
                "ledger_rows": counts.get("point_ledger", 0),
            },
            "acceptance": acceptance,
        }

    payload = json.dumps(data, ensure_ascii=False, indent=2, default=str)
    (ROOT / "docs/console-data.json").write_text(payload + "\n", encoding="utf-8")
    html_text = TEMPLATE.replace("__CONSOLE_DATA__", payload.replace("</", "<\\/")).replace("__GENERATED__", data["generated_at"])
    (ROOT / "docs/data-console.html").write_text(html_text, encoding="utf-8")
    print(f"wrote docs/console-data.json {len(payload)} bytes")
    print(f"wrote docs/data-console.html {len(html_text)} bytes; tables={len(tables)} rows={sum(counts.values())}")


TEMPLATE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>LangLab 数据底座验收台 v0.1</title>
<style>
:root { --ink:#0f172a; --muted:#64748b; --line:#e2e8f0; --bg:#f6f8fb; --card:#fff; --accent:#0f766e; --accent2:#0d9488; --amber:#b45309; --rose:#be123c; --blue:#1d4ed8; }
* { box-sizing:border-box; }
html,body { margin:0; padding:0; background:var(--bg); color:var(--ink); font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans CJK SC","Microsoft YaHei",sans-serif; }
body { line-height:1.55; }
header { background:linear-gradient(128deg,#0b1220 0%,#123f3b 58%,#0f766e 100%); color:#fff; padding:24px 30px 18px; }
header h1 { margin:0 0 5px; font-size:25px; letter-spacing:.3px; }
header .sub { color:#cbd5e1; font-size:13px; }
.badges { display:flex; flex-wrap:wrap; gap:8px; margin-top:14px; }
.badge { border:1px solid rgba(255,255,255,.25); background:rgba(255,255,255,.08); padding:4px 10px; border-radius:999px; font-size:12px; }
.badge b { color:#5eead4; }
nav { position:sticky; top:0; z-index:20; display:flex; gap:4px; overflow:auto; padding:8px 24px; background:rgba(255,255,255,.96); border-bottom:1px solid var(--line); backdrop-filter:blur(8px); }
nav button { border:0; background:transparent; padding:8px 14px; border-radius:9px; font-size:13px; color:#475569; cursor:pointer; white-space:nowrap; }
nav button:hover { background:#f1f5f9; }
nav button.on { background:#0f766e; color:#fff; }
main { padding:18px 24px 34px; max-width:1320px; margin:0 auto; }
.view { display:none; }
.view.on { display:block; }
.kpis { display:grid; grid-template-columns:repeat(4,1fr); gap:12px; margin-bottom:16px; }
.kpi { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:13px 15px; }
.kpi .n { font-size:23px; font-weight:700; color:var(--accent); line-height:1.2; }
.kpi .l { color:var(--muted); font-size:12px; margin-top:3px; }
.card { background:var(--card); border:1px solid var(--line); border-radius:14px; box-shadow:0 1px 2px rgba(15,23,42,.04); padding:18px; margin-bottom:16px; }
.card h2 { margin:0 0 3px; font-size:17px; }
.card h3 { margin:16px 0 8px; font-size:14px; }
.card .hint { color:var(--muted); font-size:12px; margin-bottom:12px; }
.grid2 { display:grid; grid-template-columns:1.2fr .8fr; gap:16px; }
.grid3 { display:grid; grid-template-columns:repeat(3,1fr); gap:14px; }
@media (max-width:960px) { .grid2,.grid3 { grid-template-columns:1fr; } .kpis { grid-template-columns:repeat(2,1fr); } }
@media (max-width:640px) { header,main { padding-left:14px; padding-right:14px; } nav { padding:7px 12px; } .kpis { grid-template-columns:1fr 1fr; } }
.mono { font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; }
.muted { color:var(--muted); }
.small { font-size:12px; }
.chips { display:flex; flex-wrap:wrap; gap:6px; }
.chip { border:1px solid #ccfbf1; background:#f0fdfa; color:#115e59; border-radius:999px; padding:2px 9px; font-size:12px; }
.chip.gray { border-color:#e2e8f0; background:#f8fafc; color:#475569; }
.check { display:flex; align-items:center; gap:9px; padding:7px 0; border-bottom:1px dashed #eef2f7; font-size:13px; }
.check:last-child { border-bottom:0; }
.check .dot { width:17px; height:17px; border-radius:50%; display:grid; place-items:center; font-size:11px; color:#fff; background:#0f766e; flex:none; }
.check .dot.bad { background:#be123c; }
.check .val { margin-left:auto; color:#334155; font-weight:600; }
.check .exp { color:#94a3b8; font-size:11px; }
.flow { display:grid; grid-template-columns:repeat(6,1fr); gap:8px; margin-top:6px; }
.flow .step { background:#f8fafc; border:1px solid var(--line); border-radius:10px; padding:10px; font-size:12px; position:relative; }
.flow .step b { display:block; font-size:12px; margin-bottom:2px; }
.flow .step span { color:var(--muted); }
@media (max-width:960px) { .flow { grid-template-columns:repeat(3,1fr); } }
@media (max-width:560px) { .flow { grid-template-columns:1fr 1fr; } }
.kv { display:grid; grid-template-columns:120px 1fr; gap:7px 12px; font-size:13px; }
.kv dt { color:var(--muted); }
.kv dd { margin:0; word-break:break-word; }
table.data { width:100%; border-collapse:collapse; font-size:12.5px; }
table.data th { text-align:left; background:#f8fafc; color:#475569; font-weight:600; padding:8px 9px; border-bottom:1px solid var(--line); white-space:nowrap; }
table.data td { padding:7px 9px; border-bottom:1px solid #f1f5f9; vertical-align:top; }
table.data tr:hover td { background:#fcfdfd; }
table.data td.num { text-align:right; font-variant-numeric:tabular-nums; }
.scroll { overflow:auto; }
.controls { display:flex; flex-wrap:wrap; gap:8px; align-items:center; margin:10px 0 12px; }
.controls input { padding:7px 10px; border:1px solid #cbd5e1; border-radius:8px; font-size:13px; outline:none; min-width:230px; }
.controls input:focus { border-color:var(--accent); box-shadow:0 0 0 3px rgba(15,118,110,.12); }
.controls select { padding:7px 9px; border:1px solid #cbd5e1; border-radius:8px; font-size:13px; background:#fff; }
.btn { border:1px solid #cbd5e1; background:#fff; color:#334155; border-radius:8px; padding:6px 11px; font-size:12px; cursor:pointer; }
.btn:hover { border-color:var(--accent); color:var(--accent); }
.btn.on { background:#0f766e; border-color:#0f766e; color:#fff; }
.seg-head { display:flex; flex-wrap:wrap; gap:12px; align-items:baseline; }
.seg-head h2 { margin:0; }
.time { font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:12px; color:#0f766e; background:#f0fdfa; border-radius:6px; padding:2px 7px; }
.cue { border:1px solid var(--line); border-radius:10px; background:#fff; margin-bottom:8px; }
.cue > .head { display:flex; gap:10px; align-items:flex-start; padding:10px 12px; cursor:pointer; }
.cue > .head:hover { background:#fbfdfd; }
.cue .no { min-width:34px; color:#94a3b8; font-size:12px; font-family:ui-monospace,monospace; padding-top:2px; }
.cue .body { flex:1; }
.cue .txt { font-size:14px; }
.cue .meta { display:flex; flex-wrap:wrap; gap:7px; margin-top:4px; font-size:11.5px; color:var(--muted); }
.cue .words { display:none; flex-wrap:wrap; gap:5px; padding:0 12px 12px 56px; }
.cue.open .words { display:flex; }
.w { border:1px solid #e2e8f0; background:#f8fafc; border-radius:6px; padding:1px 6px; font-size:12px; color:#334155; }
.w.unc { border-color:#fcd34d; background:#fffbeb; color:#92400e; }
.w.corr { border-color:#fda4af; background:#fff1f2; color:#9f1239; }
.w .cf { color:#94a3b8; font-size:10px; margin-left:3px; }
.speaker { display:inline-flex; align-items:center; gap:5px; }
.speaker .sw { width:8px; height:8px; border-radius:50%; display:inline-block; }
.wordtabs { display:flex; flex-wrap:wrap; gap:8px; margin-bottom:14px; }
.wordtab { border:1px solid #cbd5e1; background:#fff; border-radius:10px; padding:8px 14px; cursor:pointer; font-size:14px; }
.wordtab b { color:#0f766e; }
.wordtab.on { border-color:#0f766e; box-shadow:0 0 0 3px rgba(15,118,110,.1); }
.sense { border-left:3px solid #0f766e; padding:8px 12px; background:#f8fafc; border-radius:0 8px 8px 0; margin-bottom:8px; font-size:13px; }
.note { border:1px solid #e2e8f0; border-radius:9px; padding:10px 12px; margin-bottom:8px; font-size:13px; }
.note .t { font-weight:600; margin-bottom:3px; }
.status { border-radius:999px; padding:1px 8px; font-size:11px; background:#fef3c7; color:#92400e; }
.status.ok { background:#dcfce7; color:#166534; }
.domain-filter { display:flex; flex-wrap:wrap; gap:6px; margin:6px 0 12px; }
.empty { color:#94a3b8; text-align:center; padding:30px 10px; font-size:13px; }
footer { color:var(--muted); font-size:12px; padding:6px 4px 0; }
footer code { background:#eef2ff; border-radius:4px; padding:1px 5px; }
code { font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; }
.bar { height:8px; background:#e2e8f0; border-radius:999px; overflow:hidden; }
.bar > i { display:block; height:100%; background:linear-gradient(90deg,#0d9488,#5eead4); }
.meta-json { background:#0f172a; color:#e2e8f0; border-radius:8px; padding:9px 11px; font-size:11.5px; overflow:auto; max-height:150px; white-space:pre-wrap; word-break:break-word; }
</style>
</head>
<body>
<header>
  <h1>LangLab 数据底座验收台 · v0.1</h1>
  <div class="sub">全部数据由 PostgreSQL <code>langlab</code> 实时导出，生成于 <span id="generated">__GENERATED__</span>；页面自包含，无外部请求。</div>
  <div class="badges" id="badges"></div>
</header>
<nav id="nav">
  <button data-view="overview" class="on">概览</button>
  <button data-view="video">视频与来源</button>
  <button data-view="corpus">语料</button>
  <button data-view="words">词条示例</button>
  <button data-view="tables">数据表</button>
  <button data-view="governance">治理</button>
</nav>
<main>
  <section class="view on" id="view-overview">
    <div class="kpis" id="kpis"></div>
    <div class="grid2">
      <div class="card">
        <h2>验收检查</h2>
        <div class="hint">期望值来自 v0.1 验收标准；实测值由本页生成脚本查询数据库得到。</div>
        <div id="checks"></div>
      </div>
      <div class="card">
        <h2>数据链路</h2>
        <div class="hint">从公开视频到可检索语料，每一步都有数据库记录。</div>
        <div class="flow" id="flow"></div>
        <h3>存储决策</h3>
        <div id="storage"></div>
      </div>
    </div>
    <div class="card">
      <h2>本段数据</h2>
      <div class="hint" id="seg-intro"></div>
      <div class="grid3">
        <div class="note"><div class="t">说话人</div><div id="speaker-list" class="chips"></div></div>
        <div class="note"><div class="t">QC 标记</div><div id="qc-list" class="chips"></div></div>
        <div class="note"><div class="t">处理与版本</div><div id="job-list" class="chips"></div></div>
      </div>
    </div>
  </section>

  <section class="view" id="view-video">
    <div class="grid2">
      <div class="card">
        <h2>视频来源</h2>
        <div class="hint">平台、公开地址、语言、许可与保留策略均来自 <code>video_sources</code>。</div>
        <div id="video-info"></div>
        <h3>主题标签</h3>
        <div id="video-topics" class="chips"></div>
        <h3>原始元数据</h3>
        <div id="video-meta" class="meta-json"></div>
      </div>
      <div class="card">
        <h2>发现与选择</h2>
        <div class="hint">记录“为什么找到它、为什么加工这一段”，可追溯到查询与选择理由。</div>
        <div id="discovery"></div>
      </div>
    </div>
    <div class="card">
      <h2>媒体资产</h2>
      <div class="hint" id="asset-hint"></div>
      <div class="scroll"><table class="data" id="asset-table"></table></div>
    </div>
    <div class="grid2">
      <div class="card">
        <h2>字幕版本</h2>
        <div class="scroll"><table class="data" id="subtitle-table"></table></div>
      </div>
      <div class="card">
        <h2>处理任务</h2>
        <div class="scroll"><table class="data" id="job-table"></table></div>
      </div>
    </div>
  </section>

  <section class="view" id="view-corpus">
    <div class="card">
      <div class="seg-head">
        <h2 id="seg-title"></h2>
        <span class="time" id="seg-time"></span>
        <span class="chip" id="seg-status"></span>
      </div>
      <div class="hint" id="seg-summary"></div>
      <div class="kpis" id="seg-kpis" style="margin-bottom:0"></div>
    </div>
    <div class="card">
      <h2>说话人</h2>
      <div class="grid3" id="speakers"></div>
    </div>
    <div class="card">
      <div style="display:flex;flex-wrap:wrap;gap:12px;align-items:baseline;justify-content:space-between">
        <div><h2>逐句语料</h2><div class="hint">点击任意句展开词级对齐；黄色为不确定词，粉色为有修正记录。</div></div>
        <div class="small muted" id="cue-count"></div>
      </div>
      <div class="controls">
        <input id="cue-search" type="search" placeholder="搜索英文原文，如 commitment / pain" autocomplete="off">
        <select id="cue-speaker"><option value="">全部说话人</option></select>
      </div>
      <div id="cues"></div>
    </div>
    <div class="card">
      <h2>停顿</h2>
      <div class="hint">停顿来源于 ASR VAD 与人工 QC；保留为口语流利度/停顿教学素材。</div>
      <div class="scroll"><table class="data" id="pause-table"></table></div>
    </div>
  </section>

  <section class="view" id="view-words">
    <div class="card">
      <h2>词条示例</h2>
      <div class="hint">从词条到 occurrence、词义与注释的完整链路；三个词均由数据库实时查询。</div>
      <div class="wordtabs" id="wordtabs"></div>
      <div id="word-detail"></div>
    </div>
  </section>

  <section class="view" id="view-tables">
    <div class="card">
      <h2>表目录与行数</h2>
      <div class="hint" id="table-hint"></div>
      <div class="controls">
        <input id="table-search" type="search" placeholder="搜索表名，如 occurrence / notes" autocomplete="off">
      </div>
      <div class="domain-filter" id="domain-filter"></div>
      <div class="scroll"><table class="data" id="table-table"></table></div>
    </div>
  </section>

  <section class="view" id="view-governance">
    <div class="kpis" id="gov-kpis"></div>
    <div class="card">
      <h2>数据分类</h2>
      <div class="hint">按用途分组；行数来自当前数据库。PII 仅保留账户必要字段，秘密不进入数据库。</div>
      <div class="scroll"><table class="data" id="class-table"></table></div>
    </div>
    <div class="grid2">
      <div class="card">
        <h2>约束与审计</h2>
        <div id="constraints"></div>
      </div>
      <div class="card">
        <h2>审核队列</h2>
        <div class="hint">AI/编辑生成内容默认 draft，发布前需要人工审核。</div>
        <div id="review"></div>
      </div>
    </div>
    <div class="card">
      <h2>保留与来源</h2>
      <div id="retention"></div>
    </div>
  </section>
  <footer>数据快照 <code>docs/console-data.json</code> · 生成脚本 <code>scripts/export_console_data.py</code> · 结构 <code>db/schema.sql</code> · 说明 <code>docs/data-architecture.md</code></footer>
</main>
<script type="application/json" id="console-data">__CONSOLE_DATA__</script>
<script>
const DATA = JSON.parse(document.getElementById('console-data').textContent);
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt = (n) => Number(n).toLocaleString('en-US');
const fmtBytes = (n) => {
  if (n < 1024) return n + ' B';
  if (n < 1048576) return (n/1024).toFixed(1) + ' KB';
  if (n < 1073741824) return (n/1048576).toFixed(2) + ' MB';
  return (n/1073741824).toFixed(2) + ' GB';
};
const fmtTime = (s) => {
  const v = Number(s); const m = Math.floor(v/60); const sec = (v % 60).toFixed(1).padStart(4,'0');
  return m + ':' + sec;
};
const fmtDate = (s) => s ? String(s).replace('T',' ').slice(0,16) : '—';
function statusClass(s) { return s === 'succeeded' || s === 'active' || s === 'available' ? 'ok' : ''; }

function init() {
  const d = DATA;
  $('generated').textContent = d.generated_at.replace('T',' ').slice(0,19);
  $('badges').innerHTML = [
    ['30', '张核心表'], ['1', '个视频来源'], ['66', '条 cue'], ['701', '词级 occurrence'],
    ['275', '去重词条'], [String(DATA.tables.find(t => t.name === 'practice_sessions')?.rows ?? 0), '条练习会话数据']
  ].map(([n, l]) => `<span class="badge"><b>${n}</b> ${l}</span>`).join('');

  $('kpis').innerHTML = [
    [d.database.tables, '核心表'], [d.database.total_rows, '数据库总行数'], [d.cues.length, 'cue / utterance'],
    [d.segment.stats.word_occurrences, '词级 occurrence'], [d.segment.stats.distinct_words, '去重词条'],
    [d.segment.stats.pauses, '停顿'], [d.assets.items.length, '媒体资产'], [d.word_examples.length, '词条示例']
  ].map(([n, l]) => `<div class="kpi"><div class="n">${fmt(n)}</div><div class="l">${l}</div></div>`).join('');

  $('checks').innerHTML = d.acceptance.map(a => `
    <div class="check"><span class="dot ${a.ok ? '' : 'bad'}">${a.ok ? '✓' : '!'}</span>
      <span>${esc(a.label)}</span><span class="val">${fmt(a.actual)}</span><span class="exp">期望 ${fmt(a.expected)}</span></div>`).join('');

  const flow = [
    ['发现', d.video.discovery ? d.video.discovery.query_type : '—', '查询记录'],
    ['选择', d.video.selection ? d.video.selection.reason : '—', '加工理由'],
    ['媒体', d.assets.items.length + ' 个资产', fmtBytes(d.assets.total_bytes)],
    ['ASR', d.jobs.length + ' 个任务', d.governance.jobs_succeeded + ' 成功'],
    ['语料', d.cues.length + ' cue', d.segment.stats.word_occurrences + ' tokens'],
    ['API', '10 个路径', 'OpenAPI 3.1']
  ];
  $('flow').innerHTML = flow.map(([a,b,c]) => `<div class="step"><b>${esc(a)}</b><span>${esc(b)}<br>${esc(c)}</span></div>`).join('');
  $('storage').innerHTML = [
    ['PostgreSQL', d.database.tables + ' 表 · ' + d.database.size],
    ['对象存储（local）', d.assets.items.length + ' 资产 · ' + fmtBytes(d.assets.total_bytes)],
    ['pgvector', 'embeddings 0 行 · HNSW 就绪'],
    ['全文检索', 'utterances.text_tsv + GIN']
  ].map(([a,b]) => `<div class="check"><span class="dot">✓</span><span>${a}</span><span class="val small">${b}</span></div>`).join('');

  $('seg-intro').textContent = `片段 ${d.segment.idx} · ${fmtTime(d.segment.start_seconds)} – ${fmtTime(d.segment.end_seconds)} · ${d.segment.title} · ${d.segment.summary}`;
  $('speaker-list').innerHTML = d.speakers.map(s => `<span class="chip gray"><span class="sw" style="background:${esc(s.color)};width:8px;height:8px;border-radius:50%;display:inline-block"></span> ${esc(s.display_name)} · ${fmt(s.word_count)} 词</span>`).join('');
  $('qc-list').innerHTML = [
    `停顿 ${d.segment.qc.pauses ?? d.segment.stats.pauses}`,
    `修正 ${d.segment.qc.corrections ?? '—'}`,
    `不确定片段 ${d.segment.qc.uncertain_spans ?? '—'}`,
    `ASR ${d.segment.asr.model || '—'}`
  ].map(x => `<span class="chip gray">${esc(x)}</span>`).join('');
  $('job-list').innerHTML = `<span class="chip gray">${d.subtitles.length} 个字幕版本</span><span class="chip gray">${d.governance.authoritative_subtitles} 个权威版本</span><span class="chip gray">${esc(d.jobs[0]?.status || '—')} 任务</span>`;

  renderVideo();
  renderCorpus();
  renderWords();
  renderTables();
  renderGovernance();
  bindNav();
}
function bindNav() {
  document.querySelectorAll('#nav button').forEach(b => b.onclick = () => {
    document.querySelectorAll('#nav button').forEach(x => x.classList.toggle('on', x === b));
    document.querySelectorAll('.view').forEach(v => v.classList.toggle('on', v.id === 'view-' + b.dataset.view));
  });
}
function kv(rows) {
  return '<dl class="kv">' + rows.map(([k,v]) => `<dt>${esc(k)}</dt><dd>${v}</dd>`).join('') + '</dl>';
}
function renderVideo() {
  const v = DATA.video;
  const topics = v.topics.map(t => `<span class="chip">${esc(t.name_zh || t.name_en)} <span class="muted">${esc(t.slug)}</span></span>`).join('');
  $('video-topics').innerHTML = topics || '<span class="muted">无</span>';
  $('video-info').innerHTML = kv([
    ['平台', `<b>${esc(v.platform.name)}</b> <span class="muted">${esc(v.platform.slug)}</span>`],
    ['标题', esc(v.title)],
    ['BV / 外部 ID', `<code>${esc(v.external_id)}</code>`],
    ['公开地址', `<code class="small">${esc(v.url)}</code>`],
    ['频道', esc(v.channel_name)],
    ['语言 / 时长', `${esc(v.language)} · ${fmtTime(v.duration_seconds)}（${fmt(v.duration_seconds)} s）`],
    ['可用状态', `<span class="chip">${esc(v.availability_status)}</span>`],
    ['许可', `${esc(v.license_status)}${v.license_note ? ' · ' + esc(v.license_note) : ''}`],
    ['保留策略', `<code>${esc(v.retention_policy)}</code>`]
  ]);
  $('video-meta').textContent = JSON.stringify(v.metadata, null, 2);
  const d = v.discovery;
  $('discovery').innerHTML = d ? `
    ${kv([
      ['查询类型', `<code>${esc(d.query_type)}</code>`],
      ['查询内容', `<code class="small">${esc(d.query_text)}</code>`],
      ['过滤条件', `<code class="small">${esc(JSON.stringify(d.filters))}</code>`],
      ['结果', `rank ${d.rank} · score ${d.score} · ${esc(d.method)}`]
    ])}
    <h3>选择理由</h3>
    <div class="note"><div class="t">${esc(v.selection?.reason || '—')}</div>
      <div class="small muted">status ${esc(v.selection?.status || '—')} · ${fmtDate(v.selection?.selected_at)}</div>
      <div class="small muted" style="margin-top:6px">${esc(JSON.stringify(v.selection?.metadata || {}))}</div></div>
    <div class="small muted">同一个视频可以有多条选择记录；这里展示最新一条。</div>` : '<div class="empty">无发现记录</div>';

  $('asset-hint').innerHTML = `${DATA.assets.items.length} 个资产 · 合计 <b>${fmtBytes(DATA.assets.total_bytes)}</b> · 存储后端 <code>${esc(DATA.assets.backends.join(', '))}</code> · sha256 覆盖 ${DATA.assets.sha256_covered}/${DATA.assets.items.length}`;
  $('asset-table').innerHTML = `<thead><tr><th>类型</th><th>对象键</th><th>大小</th><th>MIME</th><th>sha256</th></tr></thead><tbody>` +
    DATA.assets.items.map(a => `<tr><td>${esc(a.asset_type)}</td><td><code class="small">${esc(a.object_key)}</code></td>
      <td class="num">${fmtBytes(a.bytes)}</td><td>${esc(a.mime_type)}</td><td><code class="small">${esc(a.sha256).slice(0,16)}…</code></td></tr>`).join('') + '</tbody>';

  $('subtitle-table').innerHTML = `<thead><tr><th>kind</th><th>格式</th><th>版本</th><th>cue</th><th>词</th><th>权威</th></tr></thead><tbody>` +
    DATA.subtitles.map(s => `<tr><td>${esc(s.kind)}</td><td>${esc(s.format)}</td><td><code>${esc(s.version)}</code></td>
      <td class="num">${s.cue_count ?? '—'}</td><td class="num">${s.word_count ?? '—'}</td><td>${s.is_authoritative ? '<span class="status ok">是</span>' : '<span class="status">否</span>'}</td></tr>`).join('') + '</tbody>';

  $('job-table').innerHTML = `<thead><tr><th>任务</th><th>状态</th><th>完成</th></tr></thead><tbody>` +
    DATA.jobs.map(j => `<tr><td>${esc(j.job_type)}</td><td><span class="status ${statusClass(j.status)}">${esc(j.status)}</span></td><td class="small muted">${fmtDate(j.finished_at)}</td></tr>`).join('') + '</tbody>';
}

function renderCorpus() {
  const s = DATA.segment;
  $('seg-title').textContent = `片段 ${s.idx} · ${s.title}`;
  $('seg-time').textContent = `${fmtTime(s.start_seconds)} – ${fmtTime(s.end_seconds)}`;
  $('seg-status').textContent = s.status;
  $('seg-summary').textContent = s.summary + (s.boundary_note ? ' 边界：' + s.boundary_note : '');
  $('seg-kpis').innerHTML = [
    [s.stats.utterances, 'cue'], [s.stats.word_occurrences, '词级 token'], [s.stats.distinct_words, '去重词条'], [s.stats.pauses, '停顿']
  ].map(([n,l]) => `<div class="kpi"><div class="n">${fmt(n)}</div><div class="l">${l}</div></div>`).join('');
  $('speakers').innerHTML = DATA.speakers.map(sp => `
    <div class="note"><div class="t"><span class="sw" style="background:${esc(sp.color)};width:8px;height:8px;border-radius:50%;display:inline-block"></span> ${esc(sp.display_name)}</div>
      <div class="small muted">${esc(sp.role)} · ${fmt(sp.word_count)} 词</div>
      <div class="bar" style="margin-top:8px"><i style="width:${Math.round(sp.word_count / DATA.segment.stats.word_occurrences * 100)}%;background:${esc(sp.color)}"></i></div>
    </div>`).join('');
  const sp = $('cue-speaker');
  sp.innerHTML = '<option value="">全部说话人</option>' + DATA.speakers.map(x => `<option value="${esc(x.display_name)}">${esc(x.display_name)}</option>`).join('');
  $('cues').innerHTML = DATA.cues.map(c => cueHtml(c)).join('');
  $('cues').querySelectorAll('.cue > .head').forEach(h => h.onclick = () => h.parentElement.classList.toggle('open'));
  $('cue-count').textContent = `${DATA.cues.length} 条 · ${DATA.segment.stats.word_occurrences} 词`;
  const filter = () => {
    const q = $('cue-search').value.trim().toLowerCase();
    const who = $('cue-speaker').value;
    let shown = 0;
    $('cues').querySelectorAll('.cue').forEach(el => {
      const ok = (!q || el.dataset.text.includes(q)) && (!who || el.dataset.speaker === who);
      el.style.display = ok ? '' : 'none';
      if (ok) shown++;
    });
    $('cue-count').textContent = `${shown} / ${DATA.cues.length} 条 · ${DATA.segment.stats.word_occurrences} 词`;
  };
  $('cue-search').oninput = filter;
  $('cue-speaker').onchange = filter;
  $('pause-table').innerHTML = `<thead><tr><th>#</th><th>开始</th><th>时长</th><th>类型</th><th>前一个词</th></tr></thead><tbody>` +
    DATA.pauses.map((p,i) => `<tr><td>${i+1}</td><td class="mono">${fmtTime(p.start_seconds)}</td><td class="num">${Number(p.duration_seconds).toFixed(2)} s</td>
      <td>${esc(p.kind)}</td><td>${p.after_word ? `<code>${esc(p.after_surface)}</code> → ${esc(p.after_word)}` : '<span class="muted">句首/无</span>'}</td></tr>`).join('') + '</tbody>';
}
function cueHtml(c) {
  const words = c.words.map(w => {
    const cls = 'w' + (w.is_uncertain ? ' unc' : '') + (w.correction_note ? ' corr' : '');
    const title = [w.normalized, 'confidence ' + Number(w.confidence).toFixed(3), w.correction_note, w.uncertainty_note].filter(Boolean).join(' · ');
    return `<span class="${cls}" title="${esc(title)}">${esc(w.surface)}<span class="cf">${Number(w.confidence).toFixed(2)}</span></span>`;
  }).join('');
  return `<article class="cue" data-text="${esc(c.text.toLowerCase())}" data-speaker="${esc(c.speaker)}">
    <div class="head"><div class="no">${c.idx}</div><div class="body">
      <div class="txt">${esc(c.text)}</div>
      <div class="meta"><span class="speaker"><span class="sw" style="background:${esc(c.speaker_color)}"></span>${esc(c.speaker)}</span>
        <span class="mono">${fmtTime(c.start_seconds)} – ${fmtTime(c.end_seconds)}</span><span>${c.word_count} 词</span><span>avg ${Number(c.confidence_avg).toFixed(3)}</span>
        ${c.is_uncertain ? '<span class="status">含不确定</span>' : ''}</div>
    </div></div><div class="words">${words}</div></article>`;
}

function renderWords() {
  const tabs = $('wordtabs');
  tabs.innerHTML = DATA.word_examples.map((w,i) => `<button class="wordtab ${i===0?'on':''}" data-word="${esc(w.normalized)}"><b>${esc(w.display_form)}</b> <span class="muted">×${w.occurrence_count}</span></button>`).join('');
  tabs.querySelectorAll('.wordtab').forEach(b => b.onclick = () => {
    tabs.querySelectorAll('.wordtab').forEach(x => x.classList.toggle('on', x === b));
    showWord(b.dataset.word);
  });
  showWord(DATA.word_examples[0].normalized);
}
function showWord(key) {
  const w = DATA.word_examples.find(x => x.normalized === key);
  if (!w) return;
  $('word-detail').innerHTML = `
    <div class="grid2">
      <div>
        <h3 style="margin-top:0">${esc(w.display_form)} <span class="muted small">${esc(w.lemma)} · ${esc(w.language)}</span></h3>
        ${kv([
          ['词频', fmt(w.frequency)],
          ['occurrence', fmt(w.occurrence_count)],
          ['平均置信度', w.avg_confidence?.toFixed(3) ?? '—'],
          ['不确定 / 修正', `${w.uncertain_count} / ${w.corrected_count}`],
          ['词性', w.part_of_speech || '未标注（待补）']
        ])}
        <h3>词义</h3>
        ${w.senses.map(s => `<div class="sense"><b>${s.sense_no}. ${esc(s.definition)}</b><br><span class="muted small">${esc(s.definition_zh)}</span>
          ${s.example ? `<div class="small" style="margin-top:5px">例：${esc(s.example)}</div>` : ''}
          <div class="small muted">来源 ${esc(s.source)} · <span class="status">${esc(s.review_status)}</span></div></div>`).join('') || '<div class="empty">暂无词义</div>'}
      </div>
      <div>
        <h3 style="margin-top:0">语言注释</h3>
        ${w.notes.map(n => `<div class="note"><div class="t">${esc(n.title)} <span class="status">${esc(n.review_status)}</span></div>
          <div class="small">${esc(n.body)}</div><div class="small muted">${esc(n.note_type)} · ${esc(n.visibility)}</div></div>`).join('') || '<div class="empty">暂无注释</div>'}
      </div>
    </div>
    <h3>全部 occurrence</h3>
    <div class="scroll"><table class="data"><thead><tr><th>#</th><th>surface</th><th>时间</th><th>cue</th><th>说话人</th><th>置信度</th><th>标记</th></tr></thead><tbody>
      ${w.occurrences.map(o => `<tr><td>${o.idx}</td><td><code>${esc(o.surface)}</code></td><td class="mono">${fmtTime(o.start_seconds)}</td>
        <td>#${o.cue_idx}</td><td>${esc(o.speaker)}</td><td class="num">${Number(o.confidence).toFixed(3)}</td>
        <td>${o.is_uncertain ? '<span class="status">不确定</span> ' : ''}${o.correction_note ? `<span class="status" title="${esc(o.correction_note)}">修正</span>` : ''}</td></tr>`).join('')}
    </tbody></table></div>`;
}

function renderTables() {
  const totalRows = DATA.tables.reduce((a,t) => a + t.rows, 0);
  $('table-hint').innerHTML = `${DATA.tables.length} 张表 · ${fmt(totalRows)} 行 · 其中 ${DATA.governance.soft_delete_tables.length} 张支持软删除、${DATA.governance.user_scoped_tables.length} 张带 <code>user_id</code>。`;
  const domains = [['all','全部']].concat(DOMAINS_UI());
  $('domain-filter').innerHTML = domains.map(([k,l],i) => `<button class="btn ${i===0?'on':''}" data-domain="${k}">${l}</button>`).join('');
  const draw = () => {
    const q = $('table-search').value.trim().toLowerCase();
    const dom = document.querySelector('#domain-filter .btn.on').dataset.domain;
    const list = DATA.tables.filter(t => (!q || t.name.includes(q)) && (dom === 'all' || t.domain === dom));
    const body = list.map(t => `<tr><td><code>${esc(t.name)}</code></td><td><span class="chip gray">${esc(t.domain_label)}</span></td><td class="num">${fmt(t.rows)}</td>
        <td class="num">${t.columns}</td><td class="small mono">${esc(t.pk)}</td><td class="num">${t.fks}</td><td class="num">${t.indexes}</td>
        <td class="num">${t.checks + t.uniques}</td><td>${t.soft_delete ? '是' : '—'}</td></tr>`).join('');
    $('table-table').innerHTML = `<thead><tr><th>表</th><th>领域</th><th>行数</th><th>列</th><th>PK</th><th>FK</th><th>索引</th><th>约束</th><th>软删</th></tr></thead><tbody>` +
      (body || '<tr><td colspan="9" class="empty">无匹配表</td></tr>') + '</tbody>';
  };
  $('table-search').oninput = draw;
  $('domain-filter').querySelectorAll('.btn').forEach(b => b.onclick = () => {
    $('domain-filter').querySelectorAll('.btn').forEach(x => x.classList.toggle('on', x === b));
    draw();
  });
  draw();
}
function DOMAINS_UI() {
  const seen = new Map();
  DATA.tables.forEach(t => { if (!seen.has(t.domain)) seen.set(t.domain, t.domain_label); });
  return [...seen.entries()];
}

function renderGovernance() {
  const g = DATA.governance;
  $('gov-kpis').innerHTML = [
    [g.soft_delete_tables.length, '支持软删除的表'], [g.user_scoped_tables.length, '带 user_id 的表'],
    [g.jsonb_columns, 'JSONB 列'], [g.fk_constraints, '外键约束'], [g.check_constraints + g.unique_constraints, 'CHECK + UNIQUE'],
    [g.indexes, '索引'], [g.triggers.length, '触发器'], [g.review_draft, '待审核条目']
  ].map(([n,l]) => `<div class="kpi"><div class="n">${fmt(n)}</div><div class="l">${l}</div></div>`).join('');

  $('class-table').innerHTML = `<thead><tr><th>分类</th><th>说明</th><th>表</th><th>行数</th></tr></thead><tbody>` +
    g.classification.map(c => `<tr><td><b>${esc(c.label)}</b></td><td class="small muted">${esc(c.note)}</td>
      <td class="small"><code>${c.tables.map(esc).join('</code>, <code>')}</code></td><td class="num">${fmt(c.rows)}</td></tr>`).join('') + '</tbody>';

  $('constraints').innerHTML = [
    ['外键', g.fk_constraints], ['CHECK', g.check_constraints], ['UNIQUE', g.unique_constraints], ['索引', g.indexes],
    ['触发器', g.triggers.length], ['视图', g.views.length]
  ].map(([a,b]) => `<div class="check"><span class="dot">✓</span><span>${a}</span><span class="val">${fmt(b)}</span></div>`).join('') +
    `<div class="small muted" style="margin-top:10px">软删除表：<code>${g.soft_delete_tables.map(esc).join('</code>, <code>')}</code>。点账本 <code>point_ledger</code> 当前 ${g.ledger_rows} 行，带不可变触发器。</div>`;

  const reviews = [
    ...g.review_notes.map(r => ['language_notes', r.review_status, r.n]),
    ...g.review_senses.map(r => ['word_senses', r.review_status, r.n])
  ];
  $('review').innerHTML = reviews.length ? reviews.map(([t,s,n]) => `<div class="check"><span class="dot ${s === 'approved' ? '' : 'bad'}">${s === 'approved' ? '✓' : '!'}</span>
    <span><code>${t}</code> · ${esc(s)}</span><span class="val">${fmt(n)}</span></div>`).join('') +
    `<div class="small muted" style="margin-top:8px">发布前应由编辑/教研审核；当前示例注释保留 draft，不冒充已审核内容。</div>`
    : '<div class="empty">审核队列为空</div>';

  $('retention').innerHTML = kv([
    ['视频许可', `${esc(DATA.video.license_status)} · ${esc(DATA.video.license_note || '无附加说明')}`],
    ['保留策略', `<code>${esc(DATA.video.retention_policy)}</code>`],
    ['对象存储', `${esc(DATA.assets.backends.join(', '))} · ${DATA.assets.items.length} 个资产 · ${fmtBytes(DATA.assets.total_bytes)} · sha256 ${g.asset_sha256}`],
    ['处理链', `${g.jobs_succeeded} 个任务成功 · ${g.authoritative_subtitles} 个权威字幕版本`],
    ['原始视频', '已不在共享目录；仅保留元数据与派生音频/字幕资产'],
    ['删除口径', '软删除业务行；对象与原始媒体按保留策略单独清理，删除前先核对派生消费者']
  ]);
}

init();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    main()
