#!/usr/bin/env python3
"""Backup and restore verification with row/checksum parity.

Creates a temporary custom-format dump of the live database, restores it into a
throwaway database, then compares every public table:

* row count
* md5 of the ordered text representation of all rows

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

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "docs" / "health" / "backup-restore.json"
RAW_URL = os.environ.get("DATABASE_URL", "postgresql:///langlab").replace("postgresql+psycopg://", "postgresql://", 1)
_PARSED = urlsplit(RAW_URL)
SAFE_URL = f"{_PARSED.scheme}://{_PARSED.hostname or ''}{_PARSED.path}"
TIMEOUT = 180


def run(cmd: list[str], *, timeout: int = TIMEOUT, check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    if check and proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip().splitlines()
        raise RuntimeError(f"{cmd[0]} exit {proc.returncode}: {detail[0][:300] if detail else 'no output'}")
    return proc


def table_stats(dsn: str) -> tuple[dict[str, dict], str | None]:
    import psycopg

    with psycopg.connect(dsn, connect_timeout=5) as conn:
        tables = [
            row[0]
            for row in conn.execute(
                """
                SELECT table_name FROM information_schema.tables
                WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
                ORDER BY table_name
                """
            )
        ]
        stats = {}
        for table in tables:
            ident = '"' + table.replace('"', '""') + '"'
            rows = conn.execute(f"SELECT count(*) FROM public.{ident}").fetchone()[0]
            checksum = conn.execute(
                f"SELECT md5(coalesce(string_agg(t::text, '|' ORDER BY t::text), '')) FROM public.{ident} t"
            ).fetchone()[0]
            stats[table] = {"rows": rows, "md5": checksum}
        alembic = conn.execute("SELECT version_num FROM alembic_version").fetchone()
    return stats, alembic[0] if alembic else None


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
    try:
        source_stats, source_alembic = table_stats(RAW_URL)
        run(["createdb", target])
        created = True
        run(["pg_restore", "--dbname", target, "--no-owner", "--no-privileges", str(dump)])
        restored_stats, restored_alembic = table_stats(f"postgresql:///{target}")
        verify = run(["psql", f"postgresql:///{target}", "-v", "ON_ERROR_STOP=1", "-f", str(ROOT / "db/verify.sql")])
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
        rto = round(time.perf_counter() - started, 2)
        ok = not missing and not extra and not row_mismatch and not checksum_mismatch and verify_ok
        result.update(
            {
                "status": "pass" if ok else "fail",
                "tables": len(source_stats),
                "rows_total": sum(item["rows"] for item in source_stats.values()),
                "missing_tables": missing,
                "extra_tables": extra,
                "row_count_mismatches": row_mismatch,
                "checksum_mismatches": checksum_mismatch,
                "verify_sql_passed": verify_ok,
                "alembic_source": source_alembic,
                "alembic_restored": restored_alembic,
                "rto_seconds": rto,
            }
        )
        if not verify_ok:
            result["error"] = "verify.sql did not print ALL CHECKS PASSED"
        if missing or extra or row_mismatch or checksum_mismatch:
            result["error"] = "restored database does not match source"
    finally:
        if created:
            subprocess.run(["dropdb", "--if-exists", target], capture_output=True, text=True, timeout=60)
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
        f"backup restore: {result['status']} · tables={result.get('tables', '—')} "
        f"rows={result.get('rows_total', '—')} rto={result.get('rto_seconds', '—')}s "
        f"checksum_mismatch={len(result.get('checksum_mismatches', []))}"
    )
    if result.get("error"):
        print(result["error"], file=sys.stderr)
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
