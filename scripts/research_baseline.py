#!/usr/bin/env python3
"""Compute the R0 baseline from an exported research dataset.

This script only reads the Parquet files created by ``research_export.py``
through DuckDB. It verifies the manifest checksums, then reports:

* speaking attempt score distribution, attempts per learner and re-attempt rate
* listening funnel from session_start to session_end
* dataset coverage and masking assertions

Outputs ``baseline.json`` and ``baseline.md`` next to the manifest.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_EXPORTS = ROOT / "research_exports"
BASELINE_VERSION = "r0-1.0"
SCORE_BANDS = [
    ("0-59", 0.0, 60.0),
    ("60-69", 60.0, 70.0),
    ("70-79", 70.0, 80.0),
    ("80-89", 80.0, 90.0),
    ("90-100", 90.0, 100.0001),
]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_manifest(exports: Path) -> dict:
    manifest_path = exports / "manifest.json"
    if not manifest_path.exists():
        raise SystemExit(f"manifest not found: {manifest_path}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("masked") is not True or manifest.get("pii_included") is not False:
        raise SystemExit("manifest does not assert masked=True / pii_included=False")
    for dataset, meta in manifest.get("datasets", {}).items():
        path = exports / meta["file"]
        if not path.exists():
            raise SystemExit(f"dataset missing: {path}")
        actual = _sha256(path)
        if actual != meta["sha256"]:
            raise SystemExit(f"checksum mismatch for {dataset}: {actual} != {meta['sha256']}")
    return manifest


def _count(conn: duckdb.DuckDBPyConnection, dataset: str) -> int:
    return conn.execute(f"SELECT count(*) FROM {dataset}").fetchone()[0]


def _speaking_baseline(conn: duckdb.DuckDBPyConnection) -> dict:
    if _count(conn, "speaking_attempts") == 0:
        return {"status": "no_data", "attempts": 0}
    totals = conn.execute(
        """
        SELECT count(*) AS attempts,
               count(DISTINCT research_id) AS learners,
               count(DISTINCT target_unit_id) AS targets,
               round(avg(overall_score), 3) AS mean_score,
               round(median(overall_score), 3) AS median_score,
               round(avg(CASE WHEN status = 'scored' THEN 1 ELSE 0 END), 4)
                   AS scored_share
        FROM speaking_attempts
        """
    ).fetchone()
    bands = conn.execute(
        """
        SELECT CASE
                 WHEN overall_score IS NULL THEN 'missing'
                 WHEN overall_score < 60 THEN '0-59'
                 WHEN overall_score < 70 THEN '60-69'
                 WHEN overall_score < 80 THEN '70-79'
                 WHEN overall_score < 90 THEN '80-89'
                 ELSE '90-100'
               END AS band,
               count(*) AS attempts,
               round(count(*) * 1.0 / sum(count(*)) OVER (), 4) AS share
        FROM speaking_attempts
        GROUP BY 1
        ORDER BY 1
        """
    ).fetchall()
    by_level = conn.execute(
        """
        SELECT coalesce(level, 'unknown') AS level,
               count(*) AS attempts,
               round(avg(overall_score), 3) AS mean_score,
               count(DISTINCT research_id) AS learners
        FROM speaking_attempts
        GROUP BY 1
        ORDER BY 1
        """
    ).fetchall()
    per_learner = conn.execute(
        """
        SELECT round(avg(attempts), 3) AS mean_attempts_per_learner,
               round(median(attempts), 3) AS median_attempts_per_learner,
               max(attempts) AS max_attempts_per_learner
        FROM (
            SELECT research_id, count(*) AS attempts
            FROM speaking_attempts
            GROUP BY 1
        )
        """
    ).fetchone()
    reattempt = conn.execute(
        """
        SELECT round(avg(CASE WHEN attempts > 1 THEN 1 ELSE 0 END), 4) AS reattempt_share
        FROM (
            SELECT research_id, target_unit_id, count(*) AS attempts
            FROM speaking_attempts
            GROUP BY 1, 2
        )
        """
    ).fetchone()
    band_lookup = {row[0]: {"attempts": row[1], "share": row[2]} for row in bands}
    return {
        "status": "ok",
        "attempts": totals[0],
        "learners": totals[1],
        "targets": totals[2],
        "mean_score": totals[3],
        "median_score": totals[4],
        "scored_share": totals[5],
        "score_bands": [
            {"band": name, **band_lookup.get(name, {"attempts": 0, "share": 0.0})}
            for name, _, _ in SCORE_BANDS
        ]
        + ([{"band": "missing", **band_lookup["missing"]}] if "missing" in band_lookup else []),
        "by_target_level": [
            {"target_level": row[0], "attempts": row[1], "mean_score": row[2], "learners": row[3]}
            for row in by_level
        ],
        "per_learner": {
            "mean": per_learner[0],
            "median": per_learner[1],
            "max": per_learner[2],
        },
        "reattempt_share": reattempt[0],
    }


def _listening_baseline(conn: duckdb.DuckDBPyConnection) -> dict:
    if _count(conn, "listening_events") == 0:
        return {"status": "no_data", "stages": []}
    rows = conn.execute(
        """
        WITH per_session AS (
            SELECT session_id,
                   max(CASE WHEN event_type = 'session_start' THEN 1 ELSE 0 END) AS started,
                   max(CASE WHEN event_type = 'preview_open' THEN 1 ELSE 0 END) AS previewed,
                   max(CASE WHEN event_type = 'preview_complete' THEN 1 ELSE 0 END) AS preview_done,
                   max(CASE WHEN event_type = 'play' THEN 1 ELSE 0 END) AS played,
                   max(CASE WHEN event_type = 'sentence_complete' THEN 1 ELSE 0 END) AS sentence_done,
                   max(CASE WHEN event_type = 'loop_complete' THEN 1 ELSE 0 END) AS looped,
                   max(CASE WHEN event_type = 'session_end' THEN 1 ELSE 0 END) AS ended
            FROM listening_events
            GROUP BY 1
        )
        SELECT count(*) AS sessions,
               sum(started) AS started,
               sum(previewed) AS previewed,
               sum(preview_done) AS preview_done,
               sum(played) AS played,
               sum(sentence_done) AS sentence_done,
               sum(looped) AS looped,
               sum(ended) AS ended
        FROM per_session
        """
    ).fetchone()
    labels = [
        ("session_start", rows[1]),
        ("preview_open", rows[2]),
        ("preview_complete", rows[3]),
        ("play", rows[4]),
        ("sentence_complete", rows[5]),
        ("loop_complete", rows[6]),
        ("session_end", rows[7]),
    ]
    base = rows[0] or 0
    stages = [
        {
            "stage": label,
            "sessions": int(value or 0),
            "share_of_sessions": round((value or 0) / base, 4) if base else 0.0,
        }
        for label, value in labels
    ]
    return {"status": "ok", "sessions": base, "stages": stages}


def build_baseline(exports: Path) -> dict:
    manifest = verify_manifest(exports)
    connection = duckdb.connect(str(exports / "research.duckdb"), read_only=True)
    try:
        speaking = _speaking_baseline(connection)
        listening = _listening_baseline(connection)
        coverage = {
            name: _count(connection, name) for name in manifest["datasets"]
        }
    finally:
        connection.close()
    return {
        "baseline_version": BASELINE_VERSION,
        "generated_at": datetime.now(UTC).isoformat(),
        "window": {"start": manifest["start"], "end": manifest["end"]},
        "modules": manifest.get("modules", []),
        "masked": manifest["masked"],
        "pii_included": manifest["pii_included"],
        "coverage": coverage,
        "speaking": speaking,
        "listening": listening,
        "limitations": [
            "R0 baseline is descriptive only; no causal or adaptive claims.",
            "Only currently consented pseudonymous subjects are exported.",
            "Score bands treat every attempt as equal weight; delayed retention "
            "outcomes are not part of this baseline.",
        ],
    }


def _markdown(baseline: dict) -> str:
    lines = [
        "# R0 测量基线",
        "",
        f"- 窗口：{baseline['window']['start']} → {baseline['window']['end']}",
        f"- 数据脱敏：{baseline['masked']}；含 PII：{baseline['pii_included']}",
        "- 数据集行数：" + "，".join(
            f"{name}={rows}" for name, rows in baseline["coverage"].items()
        ),
        "",
        "## 口语尝试分布",
        "",
    ]
    speaking = baseline["speaking"]
    if speaking["status"] != "ok":
        lines.append("无口语数据。")
    else:
        lines.extend(
            [
                f"- 尝试数：{speaking['attempts']}；学习者：{speaking['learners']}；目标：{speaking['targets']}",
                f"- 均分：{speaking['mean_score']}；中位分：{speaking['median_score']}；已评分占比：{speaking['scored_share']}",
                f"- 每学习者尝试：均值 {speaking['per_learner']['mean']}，中位 {speaking['per_learner']['median']}，最大 {speaking['per_learner']['max']}",
                f"- 重复尝试占比：{speaking['reattempt_share']}",
                "",
                "| 分数段 | 尝试数 | 占比 |",
                "| --- | --- | --- |",
            ]
        )
        lines.extend(
            f"| {band['band']} | {band['attempts']} | {band['share']} |"
            for band in speaking["score_bands"]
        )
        lines.extend(
            ["", "| 目标层级 | 尝试数 | 均分 | 学习者 |", "| --- | --- | --- | --- |"]
        )
        lines.extend(
            f"| {row['target_level']} | {row['attempts']} | {row['mean_score']} | {row['learners']} |"
            for row in speaking["by_target_level"]
        )
    lines.extend(["", "## 听力漏斗", ""])
    listening = baseline["listening"]
    if listening["status"] != "ok":
        lines.append("无听力数据。")
    else:
        lines.extend(["| 阶段 | 会话数 | 占全部会话 |", "| --- | --- | --- |"])
        lines.extend(
            f"| {stage['stage']} | {stage['sessions']} | {stage['share_of_sessions']} |"
            for stage in listening["stages"]
        )
    lines.extend(["", "## 限制", ""])
    lines.extend(f"- {item}" for item in baseline["limitations"])
    lines.append("")
    return "\n".join(lines)


def _json_default(value: object) -> float | str:
    if isinstance(value, Decimal):
        return float(value)
    return str(value)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exports", type=Path, default=DEFAULT_EXPORTS)
    args = parser.parse_args(argv)
    baseline = build_baseline(args.exports)
    json_path = args.exports / "baseline.json"
    md_path = args.exports / "baseline.md"
    json_path.write_text(
        json.dumps(baseline, ensure_ascii=False, indent=2, default=_json_default),
        encoding="utf-8",
    )
    md = _markdown(baseline)
    md_path.write_text(md, encoding="utf-8")
    print(md)
    print(json.dumps({"baseline": str(json_path), "markdown": str(md_path)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
