"""Single source of truth for the physical schema inventory.

Health endpoints, the verification SQL, the backup check and the healthcheck
gate all report the same numbers. The expected catalog is fixed in code so a
drift between migrations, docs and runtime is detected instead of described.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection

APP_SCHEMAS: tuple[str, ...] = (
    "public",
    "core",
    "listening",
    "speaking",
    "reading",
    "writing",
    "guidance",
    "language",
    "research",
)

# Base tables, including public.alembic_version (migration bookkeeping).
EXPECTED_TABLE_COUNTS: dict[str, int] = {
    "public": 36,
    "core": 10,
    "listening": 4,
    "speaking": 6,
    "reading": 12,
    "writing": 9,
    "guidance": 7,
    "language": 7,
    "research": 16,
}
EXPECTED_VIEW_COUNTS: dict[str, int] = {
    "public": 2,
    "core": 7,
    "research": 3,
}
EXPECTED_TABLES = sum(EXPECTED_TABLE_COUNTS.values())
EXPECTED_VIEWS = sum(EXPECTED_VIEW_COUNTS.values())
EXPECTED_SCHEMAS = len(APP_SCHEMAS)


def schema_inventory(conn: Connection) -> dict[str, Any]:
    """Return actual base-table/view counts for the nine application schemas."""

    result = conn.execute(
        text(
            """
            SELECT table_schema,
                   count(*) FILTER (WHERE table_type = 'BASE TABLE') AS tables,
                   count(*) FILTER (WHERE table_type = 'VIEW') AS views
            FROM information_schema.tables
            WHERE table_schema = ANY(CAST(:schemas AS text[]))
            GROUP BY table_schema
            """
        ),
        {"schemas": list(APP_SCHEMAS)},
    ).mappings()
    counts = {
        schema: {"tables": 0, "views": 0}
        for schema in APP_SCHEMAS
    }
    for row in result:
        counts[row["table_schema"]] = {
            "tables": int(row["tables"]),
            "views": int(row["views"]),
        }
    return {
        "schemas": len(counts),
        "tables": sum(item["tables"] for item in counts.values()),
        "views": sum(item["views"] for item in counts.values()),
        "by_schema": counts,
    }


def database_revision(conn: Connection) -> str:
    """Return the applied Alembic revision, or ``unknown`` before migration."""

    row = conn.execute(
        text("SELECT version_num FROM public.alembic_version LIMIT 1")
    ).first()
    return str(row[0]) if row else "unknown"
