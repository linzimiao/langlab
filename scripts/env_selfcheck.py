#!/usr/bin/env python3
"""Environment self-check: one PASS/WARN/FAIL matrix per host.

Every host (local Windows, cloud sandbox, staging) runs this and pastes the same
shape of output into its ``docs/ops/hosts/<host>.md`` file, so a difference in
behaviour can be attributed to a recorded environment fact instead of guessed.

Usage:
    python3 scripts/env_selfcheck.py             # FAIL exits 1, WARN exits 0
    python3 scripts/env_selfcheck.py --strict    # WARN also exits 1

Never prints secret values. Only ``.env`` key names are reported.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CI_PYTHON = "3.12"
HEALTH_URL = "http://127.0.0.1:8000/health"
FULL_REFSPEC = "+refs/heads/*:refs/remotes/origin/*"

results: list[tuple[str, str, str]] = []


def record(level: str, name: str, detail: str) -> None:
    results.append((level, name, detail))


def run(cmd: list[str], cwd: Path = ROOT) -> tuple[int, str]:
    proc = subprocess.run(cmd, cwd=cwd, text=True, capture_output=True, check=False)
    return proc.returncode, (proc.stdout or proc.stderr).strip()


def load_env() -> dict[str, str]:
    path = ROOT / ".env"
    env: dict[str, str] = {}
    if not path.exists():
        return env
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            k, v = s.split("=", 1)
            env[k.strip()] = v.strip()
    return env


def check_git() -> None:
    code, refspec = run(["git", "config", "--get-all", "remote.origin.fetch"])
    rules = [x for x in refspec.splitlines() if x.strip()]
    if code == 0 and FULL_REFSPEC in rules:
        record("PASS", "refspec", f"full ({len(rules)} rule)")
    else:
        record("FAIL", "refspec", f"narrow: {rules}")

    code, branch = run(["git", "rev-parse", "--abbrev-ref", "HEAD"])
    record("PASS" if code == 0 else "FAIL", "branch", branch)

    code, head = run(["git", "rev-parse", "--short", "HEAD"])
    record("PASS" if code == 0 else "FAIL", "head", head)

    code, counts = run(["git", "rev-list", "--left-right", "--count", "origin/master...HEAD"])
    if code == 0 and counts:
        behind, ahead = counts.split()
        level = "PASS" if int(behind) == 0 else "FAIL"
        record(level, "behind_origin_master", behind)
    else:
        record("WARN", "behind_origin_master", "unknown (no origin/master)")

    code, files = run(["git", "status", "--porcelain=v1"])
    dirty = len([x for x in files.splitlines() if x.strip()])
    record("PASS" if dirty == 0 else "WARN", "dirty_files", str(dirty))


def repo_migration_head() -> str | None:
    versions = sorted((ROOT / "migrations" / "versions").glob("[0-9][0-9][0-9][0-9]_*.py"))
    return versions[-1].stem if versions else None


def check_migrations(env: dict[str, str]) -> None:
    head = repo_migration_head()
    record("PASS" if head else "FAIL", "migration_head_repo", head or "none")

    dsn = env.get("DATABASE_URL")
    if not dsn:
        record("WARN", "migration_head_db", "no DATABASE_URL in .env")
        return
    try:
        import psycopg

        with psycopg.connect(dsn, connect_timeout=5) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT version_num FROM alembic_version")
                row = cur.fetchone()
                db_head = row[0] if row else "empty"
                record("PASS", "migration_head_db", db_head)
                record(
                    "PASS" if db_head == head else "FAIL",
                    "migration_head_match",
                    f"db={db_head} repo={head}",
                )
    except Exception as exc:  # noqa: BLE001 - report, never crash the matrix
        record("FAIL", "migration_head_db", f"{type(exc).__name__}: {exc}")


def check_health() -> None:
    try:
        with urllib.request.urlopen(HEALTH_URL, timeout=5) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        record("PASS", "health", f"tables={body.get('tables')} views={body.get('views')}")
        record("PASS", "health_schema", str(body.get("schema_version")))
    except (urllib.error.URLError, OSError):
        record("SKIP", "health", "backend not running on 127.0.0.1:8000")


def check_runtime() -> None:
    code, py = run(["python", "-V"])
    version = py.replace("Python ", "") if code == 0 else "unknown"
    level = "PASS" if version.startswith(CI_PYTHON) else "WARN"
    record(level, "python", f"{version} (CI={CI_PYTHON})")

    code, node = run(["node", "-v"])
    record("PASS" if code == 0 else "WARN", "node", node or "not found")

    record("PASS" if (ROOT / "web" / "node_modules").exists() else "WARN",
           "web_node_modules", "present" if (ROOT / "web" / "node_modules").exists() else "missing")


def check_seed(env: dict[str, str]) -> None:
    dsn = env.get("DATABASE_URL")
    if not dsn:
        record("WARN", "seed", "no DATABASE_URL")
        return
    try:
        import psycopg

        with psycopg.connect(dsn, connect_timeout=5) as conn:
            with conn.cursor() as cur:
                for label, sql in (
                    ("segments", "SELECT count(*) FROM public.segments"),
                    ("word_occurrences", "SELECT count(*) FROM public.word_occurrences"),
                    ("language_registry", "SELECT count(*) FROM language.registry"),
                    ("language_ui_messages", "SELECT count(*) FROM language.ui_messages"),
                ):
                    cur.execute(sql)
                    n = cur.fetchone()[0]
                    record("PASS" if n > 0 else "FAIL", f"seed_{label}", str(n))
    except Exception as exc:  # noqa: BLE001
        record("FAIL", "seed", f"{type(exc).__name__}: {exc}")


def check_media() -> None:
    demo = ROOT / "web" / "public" / "media" / "demo"
    files = list(demo.rglob("*")) if demo.exists() else []
    files = [f for f in files if f.is_file()]
    total = sum(f.stat().st_size for f in files)
    level = "PASS" if files else "WARN"
    record(level, "media_demo", f"{len(files)} file(s), {total / 1e6:.1f} MB"
           + ("" if files else " -> seeds that need media will SKIP"))


def check_env_keys() -> None:
    path = ROOT / ".env"
    if not path.exists():
        record("WARN", "env_file", "missing (.env is git-ignored; recreate from .env.example)")
        return
    keys = [line.split("=", 1)[0].strip() for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.strip().startswith("#") and "=" in line]
    record("PASS", "env_keys", f"{len(keys)} keys: {','.join(sorted(keys))}")


def main(argv: list[str]) -> int:
    strict = "--strict" in argv
    env = load_env()

    check_git()
    check_migrations(env)
    check_health()
    check_runtime()
    check_seed(env)
    check_media()
    check_env_keys()

    width = max(len(name) for _, name, _ in results)
    for level, name, detail in results:
        print(f"[{level:4}] {name.ljust(width)}  {detail}")

    fails = sum(1 for lv, _, _ in results if lv == "FAIL")
    warns = sum(1 for lv, _, _ in results if lv == "WARN")
    skips = sum(1 for lv, _, _ in results if lv == "SKIP")
    print(f"\nsummary: PASS={len(results) - fails - warns - skips} WARN={warns} FAIL={fails} SKIP={skips}")

    if fails:
        return 1
    if strict and warns:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
