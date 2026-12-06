#!/usr/bin/env python3
"""Executable health check for the LangLab project.

Runs 12 weighted checks (docs, lint, tests, database, API, secrets,
dependencies, manifest, git, structure, security, data), folds in the
fixed/blocked/planned status of docs/audit/findings.json, writes
docs/health/health-snapshot.json + .md and exits non-zero if any check fails.

``--only database`` runs a subset without writing the snapshot; ``make verify``
uses that for a fast schema/data check.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
SNAPSHOT_DIR = ROOT / "docs" / "health"
SNAPSHOT = SNAPSHOT_DIR / "health-snapshot.json"
SUMMARY = SNAPSHOT_DIR / "health-snapshot.md"
FINDINGS = ROOT / "docs" / "audit" / "findings.json"
MANIFEST = ROOT / "MANIFEST.yaml"
DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql:///langlab")
PLAIN_DATABASE_URL = DATABASE_URL.replace("postgresql+psycopg://", "postgresql://", 1)
PYTHON = sys.executable

GENERATED_SKIP = {
    "MANIFEST.yaml",
    "MANIFEST.md",
    "file-ledger.html",
    "docs/audit/project-audit.html",
    "docs/health/health-snapshot.json",
    "docs/health/health-snapshot.md",
    "docs/index.html",
}

READY_DOCS = [
    "README.md",
    "CONTRIBUTING.md",
    "SECURITY.md",
    "CHANGELOG.md",
    "ROADMAP.md",
    "LICENSE",
    "docs/index.md",
    "docs/product/vision.md",
    "docs/product/prd-v0.1.md",
    "docs/product/roadmap.md",
    "docs/product/risk-register.md",
    "docs/architecture/system-overview.md",
    "docs/architecture/api-conventions.md",
    "docs/architecture/security-architecture.md",
    "docs/architecture/threat-model.md",
    "docs/adr/0002-technology-stack.md",
    "docs/adr/0003-database.md",
    "docs/adr/0004-object-storage.md",
    "docs/adr/0005-api.md",
    "docs/adr/0006-deployment.md",
    "docs/adr/0007-testing.md",
    "docs/engineering/coding-standards.md",
    "docs/engineering/testing-strategy.md",
    "docs/engineering/git-workflow.md",
    "docs/engineering/release-process.md",
    "docs/engineering/environments.md",
    "docs/operations/runbook.md",
    "docs/operations/backup-restore.md",
    "docs/operations/observability.md",
    "docs/operations/incident-response.md",
    "docs/process/definition-of-done.md",
    "docs/process/code-review-checklist.md",
    "docs/process/change-management.md",
    "docs/process/onboarding.md",
    "docs/legal/README.md",
    "docs/audit/2026-12-06-project-audit.md",
    "docs/audit/remediation-plan.md",
    "docs/audit/findings.json",
]

STRUCTURE_FILES = [
    "pyproject.toml",
    "requirements.txt",
    "requirements-dev.txt",
    "Makefile",
    "alembic.ini",
    "migrations/env.py",
    "migrations/versions/0001_baseline.py",
    ".github/workflows/ci.yml",
    ".github/pull_request_template.md",
    ".github/ISSUE_TEMPLATE/bug_report.yml",
    ".github/ISSUE_TEMPLATE/feature_request.yml",
    ".github/ISSUE_TEMPLATE/config.yml",
    ".pre-commit-config.yaml",
    "Dockerfile",
    "docker-compose.yml",
    ".dockerignore",
    ".env.example",
    ".editorconfig",
    ".gitattributes",
]


def run(cmd: list[str], *, timeout: int = 120, env: dict | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=timeout,
        env={**os.environ, **(env or {})},
    )


def first_line(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[0][:300] if lines else ""


def result(status: str, detail: str) -> tuple[str, str]:
    return status, detail


def check_docs() -> tuple[str, str]:
    missing = [relative for relative in READY_DOCS if not (ROOT / relative).is_file()]
    empty = [relative for relative in READY_DOCS if (ROOT / relative).is_file() and (ROOT / relative).stat().st_size == 0]
    if missing or empty:
        return result("fail", f"missing={missing[:5]} empty={empty[:5]}")
    return result("pass", f"{len(READY_DOCS)} required documents present")


def check_lint() -> tuple[str, str]:
    proc = run([PYTHON, "-m", "ruff", "check", "."], timeout=120)
    if proc.returncode == 0:
        return result("pass", first_line(proc.stdout) or "ruff clean")
    return result("fail", f"ruff exit {proc.returncode}: {first_line(proc.stderr or proc.stdout)}")


def check_tests() -> tuple[str, str]:
    proc = run([PYTHON, "-m", "pytest", "-q"], timeout=600)
    output = (proc.stdout or proc.stderr).strip().splitlines()
    tail = output[-1][:300] if output else "no output"
    if proc.returncode == 0:
        return result("pass", tail)
    return result("fail", f"pytest exit {proc.returncode}: {tail}")


def _table_count() -> int:
    import psycopg

    with psycopg.connect(PLAIN_DATABASE_URL, connect_timeout=5) as conn:
        return conn.execute(
            """
            SELECT count(*) FROM information_schema.tables
            WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
              AND table_name <> 'alembic_version'
            """
        ).fetchone()[0]


def _run_verify_sql() -> None:
    psql = shutil.which("psql")
    if psql:
        proc = run([psql, PLAIN_DATABASE_URL, "-v", "ON_ERROR_STOP=1", "-f", str(ROOT / "db/verify.sql")], timeout=120)
        if proc.returncode != 0:
            raise RuntimeError(f"verify.sql failed: {first_line(proc.stderr)}")
        if "ALL CHECKS PASSED" not in proc.stdout:
            raise RuntimeError("verify.sql did not print ALL CHECKS PASSED")
        return
    import psycopg

    sql = "\n".join(
        line for line in (ROOT / "db/verify.sql").read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("\\")
    )
    with psycopg.connect(PLAIN_DATABASE_URL, connect_timeout=5) as conn:
        conn.execute(sql)


def check_database() -> tuple[str, str]:
    if not MANIFEST.exists():
        return result("fail", "MANIFEST.yaml missing")
    _run_verify_sql()
    tables = _table_count()
    proc = run([PYTHON, "-m", "alembic", "current"], timeout=60, env={"DATABASE_URL": DATABASE_URL})
    if proc.returncode != 0:
        return result("fail", f"alembic current failed: {first_line(proc.stderr)}")
    if "0001_baseline" not in proc.stdout:
        return result("fail", f"database is not stamped at 0001_baseline: {first_line(proc.stdout)}")
    return result("pass", f"verify.sql passed; {tables} application tables; alembic 0001_baseline")


def check_api() -> tuple[str, str]:
    from api.main import app
    from fastapi.testclient import TestClient

    with TestClient(app) as client:
        health = client.get("/health")
        if health.status_code != 200 or health.json().get("tables") != 30:
            return result("fail", f"/health -> {health.status_code}")
        headers_ok = (
            health.headers.get("x-content-type-options") == "nosniff"
            and bool(health.headers.get("x-request-id"))
            and health.headers.get("cache-control") == "no-store"
        )
        if not headers_ok:
            return result("fail", "security headers missing on /health")
        videos = client.get("/api/v1/videos")
        if videos.status_code != 200 or len(videos.json()) != 1:
            return result("fail", f"/api/v1/videos -> {videos.status_code}")
        detail = client.get(f"/api/v1/videos/{videos.json()[0]['id']}")
        if detail.status_code != 200:
            return result("fail", f"/api/v1/videos/{{id}} -> {detail.status_code}")
        segment_id = detail.json()["segments"][0]["id"]
        cues = client.get(f"/api/v1/segments/{segment_id}/cues", params={"limit": 1})
        if cues.status_code != 200 or cues.json().get("total") != 66:
            return result("fail", f"cues -> {cues.status_code}")
        search = client.get("/api/v1/search", params={"q": "welcome"})
        if search.status_code != 200 or search.json().get("total", 0) < 1:
            return result("fail", f"search -> {search.status_code}")
        missing = client.get("/api/v1/videos/00000000-0000-0000-0000-000000000000")
        if missing.status_code != 404 or missing.json().get("error", {}).get("code") != "not_found":
            return result("fail", "error envelope missing")
    return result("pass", "health, videos, segment cues, search, 404 envelope OK")


def check_secrets() -> tuple[str, str]:
    proc = run([PYTHON, str(ROOT / "scripts/scan_secrets.py")], timeout=120)
    if proc.returncode == 0:
        return result("pass", first_line(proc.stdout))
    return result("fail", f"secret scan exit {proc.returncode}: {first_line(proc.stdout or proc.stderr)}")


def check_dependencies() -> tuple[str, str]:
    try:
        proc = run(
            [PYTHON, "-m", "pip_audit", "-r", "requirements.txt", "--format", "json", "--progress-spinner", "off"],
            timeout=180,
        )
    except subprocess.TimeoutExpired:
        return result("warn", "pip-audit timed out (network/advisory service); rerun make health")
    if proc.returncode == 0:
        try:
            data = json.loads(proc.stdout)
            count = len(data.get("dependencies", []))
            return result("pass", f"no known vulnerabilities across {count} dependencies")
        except json.JSONDecodeError:
            return result("pass", "pip-audit reported no known vulnerabilities")
    vulnerabilities = []
    try:
        data = json.loads(proc.stdout)
        for dependency in data.get("dependencies", []):
            for vulnerability in dependency.get("vulns", []):
                vulnerabilities.append(f"{dependency['name']} {vulnerability.get('id')}")
    except json.JSONDecodeError:
        pass
    if vulnerabilities:
        return result("fail", "vulnerabilities: " + ", ".join(vulnerabilities[:5]))
    return result("warn", f"pip-audit unavailable: {first_line(proc.stderr or proc.stdout)}")


def _manifest_paths(manifest: dict) -> set[str]:
    return {str(Path(entry["path"]).resolve()) for entry in manifest["files"]}


def check_manifest() -> tuple[str, str]:
    manifest = yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))
    if manifest.get("schema") != "langlab-file-governance/v0.1":
        return result("fail", "unexpected MANIFEST schema")
    files = manifest["files"]
    totals = manifest["totals"]
    scopes = {"project": 0, "environment": 0, "platform": 0}
    for entry in files:
        scopes[entry.get("scope")] = scopes.get(entry.get("scope"), 0) + 1
    expected_counts = {
        "project": totals["project_files"],
        "environment": totals["environment_files"],
        "platform": totals["platform_files"],
    }
    if scopes != expected_counts:
        return result("fail", f"MANIFEST scope counts {scopes} != totals {expected_counts}")
    if len(files) != totals["total_files"]:
        return result("fail", "MANIFEST total_files does not match entries")
    if len({entry["id"] for entry in files}) != len(files):
        return result("fail", "duplicate MANIFEST ids")
    if len({entry["path"] for entry in files}) != len(files):
        return result("fail", "duplicate MANIFEST paths")

    size_mismatch = []
    checksum_mismatch = []
    checked = 0
    for entry in files:
        if entry.get("scope") not in ("project", "platform"):
            continue
        path = Path(entry["path"])
        relative = str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else ""
        if relative in GENERATED_SKIP or relative.startswith("docs/health/"):
            continue
        if not path.exists():
            continue
        checked += 1
        if path.stat().st_size != entry["size_bytes"]:
            size_mismatch.append(str(path))
            continue
        if path.stat().st_size <= 1_000_000:
            algorithm, _, expected = entry["checksum"].partition(":")
            if algorithm == "md5":
                if hashlib.md5(path.read_bytes()).hexdigest() != expected:
                    checksum_mismatch.append(str(path))
    if size_mismatch or checksum_mismatch:
        return result("fail", f"size mismatch={size_mismatch[:3]} checksum mismatch={checksum_mismatch[:3]}")

    if not (ROOT / "file-ledger.html").is_file() or not (ROOT / "MANIFEST.md").is_file():
        return result("fail", "file-ledger.html or MANIFEST.md missing")

    unregistered = []
    git = run(["git", "ls-files"], timeout=30)
    if git.returncode == 0:
        known = _manifest_paths(manifest)
        for relative in git.stdout.splitlines():
            if relative in GENERATED_SKIP or relative.startswith("docs/health/"):
                continue
            if str((ROOT / relative).resolve()) not in known:
                unregistered.append(relative)
    if unregistered:
        return result("fail", f"{len(unregistered)} tracked files not in MANIFEST: {unregistered[:5]}")
    return result("pass", f"{len(files)} entries ({checked} hashes), scope totals, no unregistered tracked files")


def check_git() -> tuple[str, str]:
    inside = run(["git", "rev-parse", "--is-inside-work-tree"], timeout=30)
    if inside.returncode != 0 or inside.stdout.strip() != "true":
        return result("fail", "not a Git repository")
    status = run(["git", "status", "--porcelain"], timeout=30)
    tracked = run(["git", "ls-files"], timeout=30)
    sensitive = []
    for relative in tracked.stdout.splitlines():
        name = Path(relative).name
        if name == ".env.example":
            continue
        if re.search(r"(^cookies?\d*\.txt$|_url\.txt$|^playurl.*\.json$|^view\.json$|\.pem$|\.key$)", name, re.IGNORECASE):
            sensitive.append(relative)
    if sensitive:
        return result("fail", f"sensitive files tracked: {sensitive[:5]}")
    commit = run(["git", "log", "-1", "--format=%h %s"], timeout=30)
    reference = first_line(commit.stdout) or "no commit"
    if status.stdout.strip():
        changed = len(status.stdout.splitlines())
        return result("warn", f"{changed} uncommitted change(s); last commit {reference}")
    return result("pass", f"clean tree; last commit {reference}")


def check_structure() -> tuple[str, str]:
    missing = [relative for relative in STRUCTURE_FILES if not (ROOT / relative).is_file()]
    if missing:
        return result("fail", f"missing: {missing[:5]}")
    try:
        tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        return result("fail", f"pyproject.toml invalid: {exc}")
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    for target in ("health:", "ci:", "test:", "lint:"):
        if target not in makefile:
            return result("fail", f"Makefile target missing: {target}")
    workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    if "scripts/healthcheck.py" not in workflow:
        return result("fail", "CI does not run scripts/healthcheck.py")
    precommit = (ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    if "scan_secrets.py" not in precommit:
        return result("fail", "pre-commit does not run scan_secrets.py")
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    if "pgvector/pgvector:pg16" not in compose:
        return result("fail", "docker-compose does not pin pgvector/pgvector:pg16")
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    if "USER " not in dockerfile:
        return result("fail", "Dockerfile does not switch to a non-root user")
    return result("pass", f"{len(STRUCTURE_FILES)} engineering files and CI/pre-commit/compose wiring present")


def check_security() -> tuple[str, str]:
    source = (ROOT / "api/security.py").read_text(encoding="utf-8")
    for token in ("SecurityMiddleware", "RateLimiter", "payload_too_large", "install_error_handlers"):
        if token not in source:
            return result("fail", f"api/security.py missing {token}")
    main_source = (ROOT / "api/main.py").read_text(encoding="utf-8")
    if 'detail="database unavailable"' not in main_source:
        return result("fail", "health endpoint does not sanitize database errors")
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in ("cookies*.txt", "*_url.txt", "playurl*.json", ".env"):
        if pattern not in gitignore:
            return result("fail", f".gitignore missing {pattern}")

    from api.main import app
    from fastapi.testclient import TestClient

    with TestClient(app) as client:
        response = client.get("/api/v1/videos")
        if response.status_code != 200:
            return result("fail", "/api/v1/videos unavailable")
        if response.headers.get("x-content-type-options") != "nosniff":
            return result("fail", "nosniff header missing")
        if response.headers.get("x-frame-options") != "DENY":
            return result("fail", "frame denial missing")
        if response.headers.get("cache-control") != "no-store":
            return result("fail", "API cache-control missing")
        missing = client.get("/api/v1/videos/00000000-0000-0000-0000-000000000000")
        if missing.status_code != 404 or missing.json().get("error", {}).get("request_id") != missing.headers.get("x-request-id"):
            return result("fail", "error envelope/request id mismatch")
        too_large = client.post(
            "/api/v1/practice-sessions",
            content=b"{" + b" " * 1_100_000,
            headers={"content-type": "application/json"},
        )
        if too_large.status_code != 413:
            return result("fail", f"body limit not enforced: {too_large.status_code}")
    return result("pass", "headers, request id, error envelope, 1 MiB body cap verified")


def check_data() -> tuple[str, str]:
    import psycopg

    with psycopg.connect(PLAIN_DATABASE_URL, connect_timeout=5) as conn:
        counts = conn.execute(
            """
            SELECT
              (SELECT count(*) FROM utterances),
              (SELECT count(*) FROM word_occurrences),
              (SELECT count(*) FROM words),
              (SELECT count(*) FROM speakers),
              (SELECT count(*) FROM pauses),
              (SELECT count(*) FROM media_assets WHERE deleted_at IS NULL),
              (SELECT count(*) FROM processing_jobs),
              (SELECT count(*) FROM subtitle_versions WHERE deleted_at IS NULL),
              (SELECT count(*) FROM information_schema.tables
                WHERE table_schema='public' AND table_type='BASE TABLE'
                  AND table_name <> 'alembic_version')
            """
        ).fetchone()
        expected = (66, 701, 275, 2, 13, 8, 6, 3, 30)
        if tuple(counts) != expected:
            return result("fail", f"baseline counts {tuple(counts)} != {expected}")
        duration = float(conn.execute("SELECT duration_seconds FROM segments").fetchone()[0])
        if abs(duration - 224.6) > 0.001:
            return result("fail", f"segment duration {duration} != 224.6")
        bad_time = conn.execute(
            """
            SELECT count(*) FROM word_occurrences wo
            JOIN utterances u ON u.id = wo.utterance_id
            WHERE wo.start_seconds < u.start_seconds - 0.001
               OR wo.end_seconds > u.end_seconds + 0.001
               OR wo.start_seconds >= wo.end_seconds
            """
        ).fetchone()[0]
        if bad_time:
            return result("fail", f"{bad_time} word occurrences outside utterance bounds")
        bad_counts = conn.execute(
            """
            SELECT count(*) FROM utterances u
            WHERE u.word_count <> (SELECT count(*) FROM word_occurrences wo WHERE wo.utterance_id = u.id)
            """
        ).fetchone()[0]
        if bad_counts:
            return result("fail", f"{bad_counts} utterances with mismatched word_count")
        fts = conn.execute(
            "SELECT count(*) FROM utterances WHERE text_tsv @@ websearch_to_tsquery('english', 'commitment')"
        ).fetchone()[0]
        if fts < 1:
            return result("fail", "full-text search returned no rows for 'commitment'")
    return result("pass", "66 cues / 701 occurrences / 275 words / 13 pauses; timing and FTS invariants hold")


CHECKS = [
    {"id": "docs", "title": "文档完整性 / Docs", "weight": 8, "func": check_docs},
    {"id": "lint", "title": "静态检查 / Lint", "weight": 8, "func": check_lint},
    {"id": "tests", "title": "自动测试 / Tests", "weight": 16, "func": check_tests},
    {"id": "database", "title": "数据库与迁移 / Database", "weight": 10, "func": check_database},
    {"id": "api", "title": "API 冒烟 / API", "weight": 10, "func": check_api},
    {"id": "secrets", "title": "密钥扫描 / Secrets", "weight": 8, "func": check_secrets},
    {"id": "dependencies", "title": "依赖漏洞 / Dependencies", "weight": 8, "func": check_dependencies},
    {"id": "manifest", "title": "文件台账 / Manifest", "weight": 8, "func": check_manifest},
    {"id": "git", "title": "版本库状态 / Git", "weight": 6, "func": check_git},
    {"id": "structure", "title": "工程骨架 / Structure", "weight": 6, "func": check_structure},
    {"id": "security", "title": "安全基线 / Security", "weight": 6, "func": check_security},
    {"id": "data", "title": "数据质量 / Data", "weight": 6, "func": check_data},
]

STATUS_VALUE = {"pass": 1.0, "warn": 0.5, "skip": 0.5, "fail": 0.0}
STATUS_ICON = {"pass": "PASS", "warn": "WARN", "skip": "SKIP", "fail": "FAIL"}


def run_checks(selected: set[str] | None = None) -> list[dict]:
    results = []
    for spec in CHECKS:
        if selected is not None and spec["id"] not in selected:
            continue
        started = time.perf_counter()
        try:
            status, detail = spec["func"]()
        except Exception as exc:  # keep the dashboard usable when a check crashes
            status, detail = "fail", f"{type(exc).__name__}: {str(exc)[:300]}"
        results.append(
            {
                "id": spec["id"],
                "title": spec["title"],
                "weight": spec["weight"],
                "status": status,
                "score": STATUS_VALUE[status],
                "detail": detail,
                "duration_ms": round((time.perf_counter() - started) * 1000, 1),
            }
        )
    return results


def findings_summary() -> dict:
    data = json.loads(FINDINGS.read_text(encoding="utf-8"))
    weights = {"P0": 3, "P1": 2, "P2": 1}
    values = {"fixed": 1.0, "blocked": 0.5, "planned": 0.0}
    numerator = 0.0
    denominator = 0.0
    counts = {"P0": 0, "P1": 0, "P2": 0}
    statuses = {"fixed": 0, "blocked": 0, "planned": 0}
    blocked = []
    for finding in data["findings"]:
        severity = finding["severity"]
        status = finding["status"]
        counts[severity] += 1
        statuses[status] += 1
        numerator += weights[severity] * values[status]
        denominator += weights[severity]
        if status == "blocked":
            blocked.append({"id": finding["id"], "title": finding["title"], "reason": finding["blocked_reason"]})
    return {
        "total": len(data["findings"]),
        "counts_by_severity": counts,
        "counts_by_status": statuses,
        "score": round(100 * numerator / denominator) if denominator else 0,
        "baseline_score": data["baseline_score"],
        "blocked": blocked,
        "weights": weights,
        "values": values,
    }


def read_history() -> list[dict]:
    if not SNAPSHOT.is_file():
        return []
    try:
        data = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    return data.get("history", [])


def build_snapshot(results: list[dict], findings: dict) -> dict:
    total_weight = sum(item["weight"] for item in results)
    checks_score = round(100 * sum(item["weight"] * item["score"] for item in results) / total_weight) if total_weight else 0
    final_score = round(0.7 * checks_score + 0.3 * findings["score"])
    if any(item["status"] == "fail" for item in results):
        status = "fail"
    elif any(item["status"] == "warn" for item in results):
        status = "warn"
    else:
        status = "pass"
    generated_at = datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
    history = read_history() or [{"generated_at": "2026-12-06T00:00:00Z", "score": findings["baseline_score"], "status": "baseline"}]
    history.append({"generated_at": generated_at, "score": final_score, "status": status})
    history = history[-60:]

    parsed = urlparse(PLAIN_DATABASE_URL)
    safe_database = f"{parsed.scheme}://{parsed.hostname or ''}{parsed.path}" if parsed.hostname else f"{parsed.scheme}:{parsed.path}"
    return {
        "schema": "langlab-health/v1",
        "generated_at": generated_at,
        "environment": {
            "python": sys.version.split()[0],
            "database": safe_database,
            "git_commit": first_line(run(["git", "log", "-1", "--format=%h"], timeout=30).stdout) or None,
        },
        "baseline_score": findings["baseline_score"],
        "score": final_score,
        "status": status,
        "checks_score": checks_score,
        "findings_score": findings["score"],
        "checks": results,
        "findings": findings,
        "history": history,
    }


def write_snapshot(snapshot: dict) -> None:
    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    temporary = SNAPSHOT.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(SNAPSHOT)

    lines = [
        "# LangLab Health Snapshot",
        "",
        f"- Generated: `{snapshot['generated_at']}`",
        f"- Score: **{snapshot['score']}/100** (checks {snapshot['checks_score']}, findings {snapshot['findings_score']}, baseline {snapshot['baseline_score']})",
        f"- Status: `{snapshot['status']}`",
        "",
        "| Check | Weight | Status | Detail |",
        "| --- | ---: | --- | --- |",
    ]
    for item in snapshot["checks"]:
        detail = item["detail"].replace("|", "\\|")
        lines.append(f"| {item['title']} | {item['weight']} | {item['status']} | {detail} |")
    findings = snapshot["findings"]
    lines.extend(
        [
            "",
            f"Findings: {findings['counts_by_status']['fixed']} fixed, "
            f"{findings['counts_by_status']['blocked']} blocked, "
            f"{findings['counts_by_status']['planned']} planned "
            f"(weighted {findings['score']}/100).",
            "",
            "Run `make health` to refresh this snapshot and `docs/audit/project-audit.html`.",
            "",
        ]
    )
    SUMMARY.write_text("\n".join(lines), encoding="utf-8")


def print_results(snapshot: dict) -> None:
    print(f"LangLab health: {snapshot['score']}/100 [{snapshot['status'].upper()}]")
    print(f"  checks {snapshot['checks_score']}/100 · findings {snapshot['findings_score']}/100 · baseline {snapshot['baseline_score']}")
    for item in snapshot["checks"]:
        print(f"  [{STATUS_ICON[item['status']]:4}] {item['id']:12} {item['weight']:>2}w  {item['detail']}")
    statuses = snapshot["findings"]["counts_by_status"]
    print(f"  findings: {statuses['fixed']} fixed / {statuses['blocked']} blocked / {statuses['planned']} planned")
    for blocked in snapshot["findings"]["blocked"]:
        print(f"  BLOCKED {blocked['id']}: {blocked['title']}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", help="comma-separated check ids; does not write the snapshot")
    parser.add_argument("--list", action="store_true", help="list check ids")
    parser.add_argument("--json", action="store_true", help="print the snapshot as JSON")
    args = parser.parse_args()

    if args.list:
        for spec in CHECKS:
            print(f"{spec['id']:12} {spec['weight']:>2}  {spec['title']}")
        return 0

    selected = None
    if args.only:
        selected = {part.strip() for part in args.only.split(",") if part.strip()}
        unknown = selected - {spec["id"] for spec in CHECKS}
        if unknown:
            print(f"unknown check(s): {sorted(unknown)}", file=sys.stderr)
            return 2

    results = run_checks(selected)
    findings = findings_summary()
    snapshot = build_snapshot(results, findings)
    if selected is None:
        write_snapshot(snapshot)
    if args.json:
        print(json.dumps(snapshot, ensure_ascii=False, indent=2))
    elif selected is None:
        print_results(snapshot)
        print(f"snapshot: {SNAPSHOT.relative_to(ROOT)}")
    else:
        print(f"LangLab check subset: {', '.join(sorted(selected))}")
        for item in snapshot["checks"]:
            print(f"  [{STATUS_ICON[item['status']]:4}] {item['id']:12} {item['weight']:>2}w  {item['detail']}")
    return 1 if any(item["status"] == "fail" for item in results) else 0


if __name__ == "__main__":
    sys.exit(main())
