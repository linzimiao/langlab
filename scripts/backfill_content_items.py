#!/usr/bin/env python3
"""Backfill ``content_item_uuid`` from legacy ``content_item_id`` text values.

Dry-run by default.  ``--apply`` writes in batches, registering missing legacy
values in ``core.content_items`` first and then linking each row.  Safe to run
repeatedly; already-linked rows are skipped.
"""

from __future__ import annotations

import argparse
import json
import os
from typing import Any

import psycopg

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

TABLES: dict[str, tuple[str, str]] = {
    "core.activity_events": ("COALESCE(NULLIF(module_id, ''), 'core')", "activity_content"),
    "core.hint_states": ("COALESCE(NULLIF(module_id, ''), 'core')", "hint_content"),
    "core.onboarding_states": ("COALESCE(NULLIF(module_id, ''), 'core')", "onboarding_content"),
    "guidance.events": ("COALESCE(NULLIF(module_id, ''), 'guidance')", "guidance_content"),
    "guidance.sessions": ("COALESCE(NULLIF(module_id, ''), 'guidance')", "guidance_content"),
    "reading.events": ("COALESCE(NULLIF(module_id, ''), 'reading')", "reading_content"),
    "writing.events": ("COALESCE(NULLIF(module_id, ''), 'writing')", "writing_content"),
    "writing.item_usage": (
        "COALESCE(NULLIF(source_module, ''), 'writing')",
        "writing_item",
    ),
    "writing.sessions": ("'writing'", "writing_content"),
}


def _plain_url(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://", 1)


def _pending(conn: psycopg.Connection, table: str, module_expr: str, limit: int) -> list[dict]:
    rows = conn.execute(
        f"""
        SELECT id, content_item_id, {module_expr} AS module
        FROM {table}
        WHERE content_item_id IS NOT NULL
          AND content_item_uuid IS NULL
          AND length(content_item_id) BETWEEN 1 AND 200
        ORDER BY id
        LIMIT %s
        """,
        (limit,),
    ).fetchall()
    return [
        {"id": row[0], "content_item_id": row[1], "module": row[2]}
        for row in rows
    ]


def _counts(conn: psycopg.Connection, table: str) -> dict[str, int]:
    row = conn.execute(
        f"""
        SELECT count(*) FILTER (WHERE content_item_id IS NOT NULL),
               count(*) FILTER (WHERE content_item_id IS NOT NULL AND content_item_uuid IS NULL),
               count(DISTINCT content_item_id) FILTER (WHERE content_item_id IS NOT NULL)
        FROM {table}
        """
    ).fetchone()
    return {
        "rows_with_content": int(row[0] or 0),
        "rows_to_link": int(row[1] or 0),
        "distinct_values": int(row[2] or 0),
    }


def _link_batch(
    conn: psycopg.Connection, table: str, kind: str, rows: list[dict]
) -> None:
    for row in rows:
        conn.execute(
            """
            INSERT INTO core.content_items (module, kind, source_id, is_legacy)
            VALUES (%s, %s, %s, true)
            ON CONFLICT (module, kind, source_id) DO NOTHING
            """,
            (row["module"], kind, row["content_item_id"]),
        )
        conn.execute(
            f"""
            UPDATE {table} AS t
            SET content_item_uuid = ci.id
            FROM core.content_items ci
            WHERE ci.module = %s AND ci.kind = %s AND ci.source_id = %s
              AND t.id = %s AND t.content_item_uuid IS NULL
            """,
            (row["module"], kind, row["content_item_id"], row["id"]),
        )


def run(database_url: str, *, apply: bool, batch_size: int, only: str | None) -> dict[str, Any]:
    tables = {only: TABLES[only]} if only else TABLES
    summary: dict[str, Any] = {"apply": apply, "batch_size": batch_size, "tables": {}}
    with psycopg.connect(_plain_url(database_url)) as conn:
        for table, (module_expr, kind) in tables.items():
            before = _counts(conn, table)
            samples = _pending(conn, table, module_expr, 3)
            linked = 0
            if apply:
                while True:
                    batch = _pending(conn, table, module_expr, batch_size)
                    if not batch:
                        break
                    _link_batch(conn, table, kind, batch)
                    conn.commit()
                    linked += len(batch)
                after = _counts(conn, table)
            else:
                conn.rollback()
                after = before
            summary["tables"][table] = {
                "kind": kind,
                "before": before,
                "after": after,
                "linked": linked,
                "samples": [
                    {
                        "module": item["module"],
                        "content_item_id": item["content_item_id"],
                    }
                    for item in samples
                ],
            }
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-url",
        default=os.environ.get("DATABASE_URL", "postgresql:///langlab"),
    )
    parser.add_argument("--apply", action="store_true", help="write changes (default: dry-run)")
    parser.add_argument("--batch-size", type=int, default=500)
    parser.add_argument("--table", choices=sorted(TABLES), default=None)
    args = parser.parse_args()
    if args.batch_size < 1:
        parser.error("--batch-size must be >= 1")
    print(
        json.dumps(
            run(args.database_url, apply=args.apply, batch_size=args.batch_size, only=args.table),
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
