#!/usr/bin/env python3
"""Backup and restore verification with row/checksum parity.

Creates a temporary custom-format dump of the live database, restores it into a
throwaway database, then compares every table and view in the nine application
schemas:

* row count
* md5 of the ordered text representation of all rows (tables)
* view definition and row count (views)

It also runs db/verify.sql against the restored database. The temporary
database and dump are always removed. Writes docs/health/backup-restore.json.

Only the local development database is touched; the source database is never
modified. Requires pg_dump/pg_restore/createdb/dropdb/psql on PATH.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from psycopg.conninfo import make_conninfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api.platform.schema import APP_SCHEMAS, EXPECTED_SCHEMAS, EXPECTED_TABLES, EXPECTED_VIEWS  # noqa: E402
from db.seed_media_manifest import expected_media_counts  # noqa: E402

DEFAULT_OUT = ROOT / "docs" / "health" / "backup-restore.json"
RAW_URL = os.environ.get("DATABASE_URL", "postgresql:///langlab").replace("postgresql+psycopg://", "postgresql://", 1)
_PARSED = urlsplit(RAW_URL)
SAFE_URL = f"{_PARSED.scheme}://{_PARSED.hostname or ''}{_PARSED.path}"
TIMEOUT = 180


def run(
    cmd: list[str], *, timeout: int = TIMEOUT, check: bool = True, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout, env=env)
    if check and proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip().splitlines()
        raise RuntimeError(f"{cmd[0]} exit {proc.returncode}: {detail[0][:300] if detail else 'no output'}")
    return proc


def database_dsn(dbname: str) -> str:
    return make_conninfo(RAW_URL, dbname=dbname)


def restore_archive(dump: Path, target: str) -> str:
    try:
        run(["pg_restore", "--dbname", database_dsn(target), "--no-owner", "--no-privileges", str(dump)])
        return "pg_restore"
    except RuntimeError as exc:
        if "transaction_timeout" not in str(exc):
            raise
        # Newer pg_dump clients emit SET transaction_timeout, which PostgreSQL 16 rejects.
        run(["dropdb", "--if-exists", "--force", "--maintenance-db", database_dsn("postgres"), target])
        run(["createdb", "--maintenance-db", database_dsn("postgres"), target])
        with tempfile.TemporaryDirectory(prefix="langlab-restore-") as tmp:
            sql = Path(tmp) / "dump.sql"
            filtered = Path(tmp) / "dump-filtered.sql"
            run(["pg_restore", "--no-owner", "--no-privileges", "--file", str(sql), str(dump)])
            lines = [
                line
                for line in sql.read_text(encoding="utf-8").splitlines(keepends=True)
                if not line.strip().startswith("SET transaction_timeout")
            ]
            filtered.write_text("".join(lines), encoding="utf-8")
            run(["psql", "--dbname", database_dsn(target), "-v", "ON_ERROR_STOP=1", "-f", str(filtered)])
        return "pg_restore_sql_filtered"


def _ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def database_stats(dsn: str) -> tuple[dict[str, dict], dict[str, dict], str | None]:
    import psycopg

    with psycopg.connect(dsn, connect_timeout=5) as conn:
        tables = list(
            conn.execute(
                """
                SELECT table_schema, table_name
                FROM information_schema.tables
                WHERE table_schema = ANY(%s) AND table_type = 'BASE TABLE'
                ORDER BY table_schema, table_name
                """,
                (list(APP_SCHEMAS),),
            )
        )
        stats = {}
        for schema, table in tables:
            qualified = f"{_ident(schema)}.{_ident(table)}"
            rows = conn.execute(f"SELECT count(*) FROM {qualified}").fetchone()[0]
            checksum = conn.execute(
                f"SELECT md5(coalesce(string_agg(t::text, '|' ORDER BY t::text), '')) FROM {qualified} t"
            ).fetchone()[0]
            stats[f"{schema}.{table}"] = {"rows": rows, "md5": checksum}

        views = list(
            conn.execute(
                """
                SELECT schemaname, viewname, definition
                FROM pg_views
                WHERE schemaname = ANY(%s)
                ORDER BY schemaname, viewname
                """,
                (list(APP_SCHEMAS),),
            )
        )
        view_stats = {}
        for schema, view, definition in views:
            qualified = f"{_ident(schema)}.{_ident(view)}"
            rows = conn.execute(f"SELECT count(*) FROM {qualified}").fetchone()[0]
            digest = hashlib.md5(definition.encode("utf-8")).hexdigest()
            view_stats[f"{schema}.{view}"] = {"rows": rows, "md5": digest}

        alembic = conn.execute("SELECT version_num FROM public.alembic_version").fetchone()
    return stats, view_stats, alembic[0] if alembic else None


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_restore(dump: Path, started: float) -> dict:
    target = f"langlab_health_restore_{os.getpid()}_{int(time.time())}"
    result: dict = {
        "status": "fail",
        "source": SAFE_URL,
        "dump_bytes": dump.stat().st_size,
        "dump_sha256": sha256_file(dump),
        "target": target,
    }
    created = False
    restore_mode = "pg_restore"
    try:
        source_stats, source_views, source_alembic = database_stats(RAW_URL)
        run(["createdb", "--maintenance-db", database_dsn("postgres"), target])
        created = True
        restore_mode = restore_archive(dump, target)
        restored_stats, restored_views, restored_alembic = database_stats(database_dsn(target))
        expected_assets, expected_jobs = expected_media_counts()
        verify = run(
            ["psql", "--dbname", database_dsn(target), "-v", "ON_ERROR_STOP=1", "-f", str(ROOT / "db/verify.sql")],
            env={
                **os.environ,
                "PGOPTIONS": (
                    f"-c langlab.expected_assets={expected_assets} "
                    f"-c langlab.expected_jobs={expected_jobs}"
                ),
            },
        )
        verify_ok = "ALL CHECKS PASSED" in verify.stdout

        missing = sorted(set(source_stats) - set(restored_stats))
        extra = sorted(set(restored_stats) - set(source_stats))
        row_mismatch = [
            {"table": table, "source": source_stats[table]["rows"], "restored": restored_stats[table]["rows"]}
            for table in sorted(set(source_stats) & set(restored_stats))
            if source_stats[table]["rows"] != restored_stats[table]["rows"]
        ]
        checksum_mismatch = [
            table
            for table in sorted(set(source_stats) & set(restored_stats))
            if source_stats[table]["md5"] != restored_stats[table]["md5"]
        ]
        missing_views = sorted(set(source_views) - set(restored_views))
        extra_views = sorted(set(restored_views) - set(source_views))
        view_mismatch = [
            {
                "view": view,
                "source_rows": source_views[view]["rows"],
                "restored_rows": restored_views[view]["rows"],
                "definition_matches": source_views[view]["md5"] == restored_views[view]["md5"],
            }
            for view in sorted(set(source_views) & set(restored_views))
            if source_views[view] != restored_views[view]
        ]
        schemas = len({name.split(".", 1)[0] for name in source_stats})
        rto = round(time.perf_counter() - started, 2)
        ok = (
            not missing
            and not extra
            and not row_mismatch
            and not checksum_mismatch
            and not missing_views
            and not extra_views
            and not view_mismatch
            and verify_ok
            and len(source_stats) >= EXPECTED_TABLES
            and len(source_views) >= EXPECTED_VIEWS
            and schemas >= EXPECTED_SCHEMAS
        )
        result.update(
            {
                "status": "pass" if ok else "fail",
                "schemas": schemas,
                "tables": len(source_stats),
                "views": len(source_views),
                "rows_total": sum(item["rows"] for item in source_stats.values()),
                "view_rows_total": sum(item["rows"] for item in source_views.values()),
                "missing_tables": missing,
                "extra_tables": extra,
                "missing_views": missing_views,
                "extra_views": extra_views,
                "row_count_mismatches": row_mismatch,
                "checksum_mismatches": checksum_mismatch,
                "view_mismatches": view_mismatch,
                "verify_sql_passed": verify_ok,
                "alembic_source": source_alembic,
                "alembic_restored": restored_alembic,
                "restore_mode": restore_mode,
                "expected_assets": expected_assets,
                "expected_jobs": expected_jobs,
                "rto_seconds": rto,
            }
        )
        if not verify_ok:
            result["error"] = "verify.sql did not print ALL CHECKS PASSED"
        if missing or extra or row_mismatch or checksum_mismatch:
            result["error"] = "restored database does not match source"
        if missing_views or extra_views or view_mismatch:
            result["error"] = "restored views do not match source"
        if len(source_stats) < EXPECTED_TABLES or len(source_views) < EXPECTED_VIEWS:
            result["error"] = (
                f"source inventory {len(source_stats)} tables / {len(source_views)} views "
                f"is smaller than expected {EXPECTED_TABLES}/{EXPECTED_VIEWS}"
            )
    finally:
        if created:
            subprocess.run(
                ["dropdb", "--if-exists", "--maintenance-db", database_dsn("postgres"), target],
                capture_output=True,
                text=True,
                timeout=60,
            )
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()

    required = ["pg_dump", "pg_restore", "createdb", "dropdb", "psql"]
    missing = [tool for tool in required if not shutil.which(tool)]
    started = time.perf_counter()
    if missing:
        result = {
            "schema": "langlab-backup-restore/v1",
            "generated_at": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "status": "unknown",
            "error": f"missing tools: {missing}",
        }
    else:
        fd, name = tempfile.mkstemp(prefix="langlab-health-", suffix=".dump")
        os.close(fd)
        dump = Path(name)
        try:
            run(["pg_dump", RAW_URL, "--format=custom", "--no-owner", "--no-privileges", "--file", str(dump)])
            result = verify_restore(dump, started)
        except Exception as exc:  # keep evidence even when restore fails
            result = {
                "schema": "langlab-backup-restore/v1",
                "generated_at": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
                "status": "fail",
                "source": SAFE_URL,
                "error": f"{type(exc).__name__}: {str(exc)[:300]}",
            }
        finally:
            dump.unlink(missing_ok=True)
    result.setdefault("schema", "langlab-backup-restore/v1")
    result.setdefault("generated_at", datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"))
    result["total_seconds"] = round(time.perf_counter() - started, 2)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"backup restore: {result['status']} · "
        f"tables={result.get('tables', '—')} views={result.get('views', '—')} "
        f"schemas={result.get('schemas', '—')} rows={result.get('rows_total', '—')} "
        f"rto={result.get('rto_seconds', '—')}s"
    )
    if result.get("error"):
        print(result["error"], file=sys.stderr)
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
