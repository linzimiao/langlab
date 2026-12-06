#!/usr/bin/env python3
"""Read-only, masked Parquet export for the research layer.

The analysis connection is forced into a read-only transaction and refuses
non-loopback servers unless ``RESEARCH_EXPORT_ALLOW_REMOTE=1`` is set. Every
dataset is keyed on the pseudonymous ``research_id``; user ids, emails and the
PII vault are never selected.

By default the command only writes local files. ``--record`` additionally
inserts one metadata row per dataset into ``research.data_exports`` (still
never touching learning tables).
"""

from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import os
import sys
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import duckdb
import psycopg
import pyarrow as pa
import pyarrow.parquet as pq
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "research_exports"
EXPORT_VERSION = "r0-1.0"


def _parse_day(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid date: {value}") from exc


def _loopback(host: str | None) -> bool:
    if host in {None, "", "localhost"}:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def connect_readonly(dsn: str) -> psycopg.Connection:
    parsed = urlparse(dsn)
    if not _loopback(parsed.hostname) and os.environ.get("RESEARCH_EXPORT_ALLOW_REMOTE") != "1":
        raise SystemExit(
            "refusing a non-loopback database; set RESEARCH_EXPORT_ALLOW_REMOTE=1 "
            "only for an explicitly approved read replica"
        )
    conn = psycopg.connect(dsn, row_factory=dict_row, autocommit=False)
    conn.execute("SET TRANSACTION READ ONLY")
    conn.execute("SET default_transaction_read_only = on")
    return conn


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _decode(row: dict[str, Any], json_fields: set[str]) -> dict[str, Any]:
    decoded = dict(row)
    for field in json_fields:
        if field in decoded:
            decoded[field] = _json(decoded[field])
    return decoded


def _write_parquet(path: Path, rows: list[dict[str, Any]]) -> int:
    if rows:
        table = pa.Table.from_pylist(rows)
    else:
        table = pa.table({"empty": pa.array([], type=pa.null())})
    pq.write_table(table, path, compression="zstd")
    return len(rows)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _consented_ids(conn: psycopg.Connection) -> list[str]:
    rows = conn.execute("SELECT research_id FROM research.consented_subjects").fetchall()
    return [row["research_id"] for row in rows]


def _events(conn, start, end, modules, ids):
    if not ids:
        return []
    rows = conn.execute(
        """
        SELECT id AS event_id, created_at::date AS event_date, created_at, client_ts,
               schema_version, module_id, event_type, session_id, research_id,
               experiment_id, variant, content_item_id, annotation_id, model_version,
               payload
        FROM core.activity_events e
        WHERE e.created_at >= %(start)s AND e.created_at < %(end)s
          AND e.research_id = ANY(%(ids)s)
          AND e.created_at >= (
              SELECT c.effective_at FROM research.consented_subjects c
              WHERE c.research_id = e.research_id
          )
          AND (%(modules)s::text[] IS NULL OR e.module_id = ANY(%(modules)s))
        ORDER BY e.created_at, e.id
        """,
        {"start": start, "end": end, "ids": ids, "modules": modules},
    ).fetchall()
    return [_decode(dict(row), {"payload"}) for row in rows]


def _listening_events(conn, start, end, ids):
    if not ids:
        return []
    rows = conn.execute(
        """
        SELECT e.id AS event_id, e.created_at::date AS event_date, e.created_at,
               e.client_ts, e.session_id, e.research_id, e.event_type, e.segment_id,
               e.alignment_unit_id, e.level, e.position_ms, e.start_ms, e.end_ms,
               e.playback_rate, e.loop_count, e.subtitle_mode, e.level_mode,
               e.reason_code, e.payload
        FROM listening.events e
        WHERE e.created_at >= %(start)s AND e.created_at < %(end)s
          AND e.research_id = ANY(%(ids)s)
          AND e.created_at >= (
              SELECT c.effective_at FROM research.consented_subjects c
              WHERE c.research_id = e.research_id
          )
        ORDER BY e.created_at, e.seq
        """,
        {"start": start, "end": end, "ids": ids},
    ).fetchall()
    return [_decode(dict(row), {"payload"}) for row in rows]


def _speaking_attempts(conn, start, end, ids):
    if not ids:
        return []
    rows = conn.execute(
        """
        SELECT a.id AS attempt_id, a.created_at::date AS attempt_date, a.created_at,
               a.research_id, sg.level, a.target_unit_id, a.direction, a.playback_rate,
               a.duration_ms, a.status, a.overall_score, a.confidence,
               a.rubric_version, a.model_version, a.feature_version, a.feedback_version,
               a.experiment_id, a.variant, a.retention
        FROM speaking.attempts a
        JOIN speaking.segments sg ON sg.id = a.target_id
        WHERE a.created_at >= %(start)s AND a.created_at < %(end)s
          AND a.research_id = ANY(%(ids)s)
          AND a.created_at >= (
              SELECT c.effective_at FROM research.consented_subjects c
              WHERE c.research_id = a.research_id
          )
        ORDER BY a.created_at, a.id
        """,
        {"start": start, "end": end, "ids": ids},
    ).fetchall()
    return [dict(row) for row in rows]


def _assessments(conn, start, end, ids):
    if not ids:
        return []
    rows = conn.execute(
        """
        SELECT id, research_id, module, kind, instrument, instrument_version, status,
               scheduled_for, started_at, completed_at, score, max_score, created_at
        FROM research.assessments a
        WHERE a.created_at >= %(start)s AND a.created_at < %(end)s
          AND a.research_id = ANY(%(ids)s)
          AND a.created_at >= (
              SELECT c.effective_at FROM research.consented_subjects c
              WHERE c.research_id = a.research_id
          )
        ORDER BY a.created_at, a.id
        """,
        {"start": start, "end": end, "ids": ids},
    ).fetchall()
    return [dict(row) for row in rows]


def _outcomes(conn, start, end, ids):
    if not ids:
        return []
    rows = conn.execute(
        """
        SELECT id, research_id, assessment_id, module, metric_key, value, unit,
               window_start, window_end, observed_at, source
        FROM research.outcomes o
        WHERE o.observed_at >= %(start)s AND o.observed_at < %(end)s
          AND o.research_id = ANY(%(ids)s)
          AND o.observed_at >= (
              SELECT c.effective_at FROM research.consented_subjects c
              WHERE c.research_id = o.research_id
          )
        ORDER BY o.observed_at, o.id
        """,
        {"start": start, "end": end, "ids": ids},
    ).fetchall()
    return [dict(row) for row in rows]


def _metric_snapshots(conn, start_date, end_date):
    rows = conn.execute(
        """
        SELECT metric_key, period, period_start, module, dimension_key, value,
               numerator, denominator, sample_size, ci_low, ci_high, ci_method,
               status, dimensions, computed_at
        FROM research.metric_snapshots
        WHERE period_start >= %(start)s AND period_start <= %(end)s
        ORDER BY period_start, metric_key
        """,
        {"start": start_date, "end": end_date},
    ).fetchall()
    return [_decode(dict(row), {"dimensions"}) for row in rows]


def _consent_summary(conn, start, end):
    rows = conn.execute(
        """
        SELECT created_at::date AS day, action, retention_days,
               count(*)::int AS actions,
               count(DISTINCT subject_id)::int AS subjects
        FROM research.consents
        WHERE created_at >= %(start)s AND created_at < %(end)s
        GROUP BY 1, 2, 3
        ORDER BY day, action
        """,
        {"start": start, "end": end},
    ).fetchall()
    return [dict(row) for row in rows]


DATASETS = {
    "events": "core activity events (module-scoped, de-identified)",
    "listening_events": "listening telemetry (de-identified)",
    "speaking_attempts": "speaking attempts with derived scores only",
    "assessments": "pre/post/delayed/transfer assessment records",
    "outcomes": "derived outcome values",
    "metric_snapshots": "metric dictionary snapshots",
    "consent_summary": "aggregated consent actions; no subject ids",
}


def build_export(conn, start_day: date, end_day: date, modules: list[str] | None) -> dict[str, list[dict]]:
    start = datetime.combine(start_day, time.min, tzinfo=UTC)
    end = datetime.combine(end_day + timedelta(days=1), time.min, tzinfo=UTC)
    ids = _consented_ids(conn)
    data: dict[str, list[dict]] = {
        "events": _events(conn, start, end, modules, ids),
        "listening_events": _listening_events(conn, start, end, ids)
        if modules is None or "listening" in modules
        else [],
        "speaking_attempts": _speaking_attempts(conn, start, end, ids)
        if modules is None or "speaking" in modules
        else [],
        "assessments": _assessments(conn, start, end, ids),
        "outcomes": _outcomes(conn, start, end, ids),
        "metric_snapshots": _metric_snapshots(conn, start_day, end_day),
        "consent_summary": _consent_summary(conn, start, end),
    }
    return data


def write_duckdb(out: Path, duckdb_path: Path) -> None:
    if duckdb_path.exists():
        duckdb_path.unlink()
    connection = duckdb.connect(str(duckdb_path))
    try:
        for dataset in DATASETS:
            parquet = (out / f"{dataset}.parquet").as_posix().replace("'", "''")
            connection.execute(
                f"CREATE VIEW {dataset} AS SELECT * FROM read_parquet('{parquet}')"
            )
        connection.execute(
            "CREATE TABLE data_dictionary AS SELECT * FROM (VALUES "
            + ", ".join(
                f"('{name}', '{description.replace(chr(39), chr(39) * 2)}')"
                for name, description in DATASETS.items()
            )
            + ") AS t(dataset, description)"
        )
    finally:
        connection.close()


def record_exports(
    dsn: str,
    out: Path,
    start_day: date,
    end_day: date,
    modules: list[str] | None,
    rows_by_dataset: dict[str, int],
    checksums: dict[str, str],
) -> None:
    conn = psycopg.connect(dsn, row_factory=dict_row)
    try:
        for dataset, row_count in rows_by_dataset.items():
            export_key = f"{start_day.isoformat()}_{end_day.isoformat()}_{dataset}"
            conn.execute(
                """
                INSERT INTO research.data_exports
                    (export_key, kind, start_date, end_date, modules, row_count,
                     path, sha256, duckdb_view, masked, status, created_by, completed_at)
                VALUES
                    (%s, 'mixed', %s, %s, %s::jsonb, %s, %s, %s, %s, true, 'completed',
                     'cli', now())
                ON CONFLICT (export_key) DO UPDATE
                SET row_count = EXCLUDED.row_count, path = EXCLUDED.path,
                    sha256 = EXCLUDED.sha256, status = 'completed',
                    completed_at = now()
                """,
                (
                    export_key,
                    start_day,
                    end_day,
                    json.dumps(modules or []),
                    row_count,
                    str(out / f"{dataset}.parquet"),
                    checksums.get(dataset),
                    dataset,
                ),
            )
        conn.commit()
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", default=os.environ.get("DATABASE_URL", "postgresql:///langlab"))
    parser.add_argument("--start", required=True, type=_parse_day)
    parser.add_argument("--end", required=True, type=_parse_day)
    parser.add_argument("--module", action="append", default=None)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--record", action="store_true")
    args = parser.parse_args(argv)
    if args.end < args.start:
        parser.error("--end must be on or after --start")
    if (args.end - args.start).days > 365:
        parser.error("R0 export is limited to a 365-day window")

    dsn = args.database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    conn = connect_readonly(dsn)
    try:
        data = build_export(conn, args.start, args.end, args.module)
    finally:
        conn.close()

    if args.dry_run:
        for dataset, rows in data.items():
            print(f"{dataset}: {len(rows)} rows")
        return 0

    args.out.mkdir(parents=True, exist_ok=True)
    rows_by_dataset: dict[str, int] = {}
    checksums: dict[str, str] = {}
    for dataset, rows in data.items():
        path = args.out / f"{dataset}.parquet"
        rows_by_dataset[dataset] = _write_parquet(path, rows)
        checksums[dataset] = _sha256(path)

    manifest = {
        "export_version": EXPORT_VERSION,
        "generated_at": datetime.now(UTC).isoformat(),
        "source": "postgresql:read-only",
        "start": args.start.isoformat(),
        "end": args.end.isoformat(),
        "modules": args.module or [],
        "masked": True,
        "pii_included": False,
        "datasets": {
            dataset: {
                "rows": rows_by_dataset[dataset],
                "file": f"{dataset}.parquet",
                "sha256": checksums[dataset],
                "description": DATASETS[dataset],
            }
            for dataset in DATASETS
        },
    }
    manifest_path = args.out / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (args.out / "views.sql").write_text(
        "\n".join(
            f"CREATE VIEW {dataset} AS SELECT * FROM read_parquet('{dataset}.parquet');"
            for dataset in DATASETS
        )
        + "\n",
        encoding="utf-8",
    )
    write_duckdb(args.out, args.out / "research.duckdb")

    if args.record:
        record_exports(
            dsn, args.out, args.start, args.end, args.module, rows_by_dataset, checksums
        )

    print(json.dumps({"out": str(args.out), "rows": rows_by_dataset, "recorded": args.record}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
