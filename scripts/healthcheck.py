#!/usr/bin/env python3
"""LangLab health v2: gate + evidence + confidence.

Gate checks are binary. Evidence checks feed Quality Confidence and the
dashboard but do not silently turn into a single score. Outputs:

* docs/health/health-snapshot.json / .md
* docs/health/pytest.xml, coverage.json
* docs/health/performance.json, backup-restore.json, mutation.json,
  license-inventory.json, check-the-checker.json, independent-review.json

Run ``make health`` for the normal path (reuses a fresh mutation report) and
``make health-full`` to force mutation testing. ``--only`` runs a subset and
never writes the snapshot.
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
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml

ROOT = Path(os.environ.get("LANGLAB_ROOT") or Path(__file__).resolve().parents[1]).resolve()


def _common_repo_root(root: Path) -> Path:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--git-common-dir"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return root
    if proc.returncode != 0 or not proc.stdout.strip():
        return root
    common = Path(proc.stdout.strip())
    if not common.is_absolute():
        common = (root / common).resolve()
    return common.parent if common.name == ".git" else root


CANONICAL_ROOT = _common_repo_root(ROOT)
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
SNAPSHOT_DIR = ROOT / "docs" / "health"
SNAPSHOT = SNAPSHOT_DIR / "health-snapshot.json"
SUMMARY = SNAPSHOT_DIR / "health-snapshot.md"
FINDINGS = ROOT / "docs" / "audit" / "findings.json"
MANIFEST = ROOT / "MANIFEST.yaml"
BLIND_SPOTS_DOC = ROOT / "docs" / "quality" / "blind-spots.md"
SCENARIOS_DOC = ROOT / "docs" / "quality" / "quality-attribute-scenarios.md"
DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql:///langlab")
PLAIN_DATABASE_URL = DATABASE_URL.replace("postgresql+psycopg://", "postgresql://", 1)
PYTHON = sys.executable
EVIDENCE: dict[str, Any] = {}

GENERATED_SKIP = {
    "MANIFEST.yaml",
    "MANIFEST.md",
    "file-ledger.html",
    "docs/audit/project-audit.html",
    "docs/index.html",
    "docs/health/health-snapshot.json",
    "docs/health/health-snapshot.md",
    "docs/health/pytest.xml",
    "docs/health/coverage.json",
    "docs/health/mutation.json",
    "docs/health/performance.json",
    "docs/health/backup-restore.json",
    "docs/health/license-inventory.json",
    "docs/health/check-the-checker.json",
    "docs/health/independent-review.json",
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
    "docs/adr/0008-auth-identity-model.md",
    "docs/adr/0009-license-proprietary.md",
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
    "docs/legal/privacy-notice-draft.md",
    "docs/legal/beta-terms-draft.md",
    "docs/legal/copyright-takedown.md",
    "docs/legal/third-party-content-policy.md",
    "docs/audit/2026-12-06-project-audit.md",
    "docs/audit/remediation-plan.md",
    "docs/audit/findings.json",
    "docs/quality/health-framework-v2.md",
    "docs/quality/metrics-catalog.md",
    "docs/quality/quality-attribute-scenarios.md",
    "docs/quality/blind-spots.md",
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
    "scripts/healthcheck.py",
    "scripts/check_the_checker.py",
    "scripts/independent_review.py",
    "scripts/performance_smoke.py",
    "scripts/backup_restore_check.py",
    "scripts/license_inventory.py",
    "scripts/run_mutation.py",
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


def tail(text: str, count: int = 3) -> list[str]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-count:]


def result(status: str, detail: str) -> tuple[str, str]:
    return status, detail


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---------------------------------------------------------------------------
# Gate checks
# ---------------------------------------------------------------------------


def check_docs() -> tuple[str, str]:
    missing = [relative for relative in READY_DOCS if not (ROOT / relative).is_file()]
    empty = [relative for relative in READY_DOCS if (ROOT / relative).is_file() and (ROOT / relative).stat().st_size == 0]
    if missing or empty:
        return result("fail", f"missing={missing[:5]} empty={empty[:5]}")
    return result("pass", f"{len(READY_DOCS)} required documents present")


def check_lint() -> tuple[str, str]:
    proc = run([PYTHON, "-m", "ruff", "check", "."], timeout=180)
    if proc.returncode == 0:
        return result("pass", first_line(proc.stdout) or "ruff clean")
    return result("fail", f"ruff exit {proc.returncode}: {first_line(proc.stderr or proc.stdout)}")


def parse_junit(path: Path) -> dict:
    root = ET.parse(path).getroot()
    cases = list(root.iter("testcase"))
    suites: dict[str, dict] = {}
    for case in cases:
        classname = case.get("classname") or ""
        parts = classname.split(".")
        suite = next((part for part in parts if part.startswith("test_")), parts[-1] if parts else "unknown")
        item = suites.setdefault(suite, {"total": 0, "failures": 0, "errors": 0, "skipped": 0})
        item["total"] += 1
        if case.find("failure") is not None:
            item["failures"] += 1
        if case.find("error") is not None:
            item["errors"] += 1
        if case.find("skipped") is not None:
            item["skipped"] += 1
    return {
        "total": len(cases),
        "failures": sum(item["failures"] for item in suites.values()),
        "errors": sum(item["errors"] for item in suites.values()),
        "skipped": sum(item["skipped"] for item in suites.values()),
        "suites": suites,
    }


def check_tests() -> tuple[str, str]:
    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    junit = SNAPSHOT_DIR / "pytest.xml"
    coverage_json = SNAPSHOT_DIR / "coverage.json"
    coverage_data = SNAPSHOT_DIR / ".coverage"
    command = [
        PYTHON,
        "-m",
        "coverage",
        "run",
        f"--data-file={coverage_data}",
        "--source=api,db",
        "-m",
        "pytest",
        "-q",
        f"--junitxml={junit}",
    ]
    proc = run(command, timeout=900)
    coverage: dict[str, Any] = {"status": "unknown"}
    try:
        cov = run(
            [PYTHON, "-m", "coverage", "json", f"--data-file={coverage_data}", "-o", str(coverage_json)],
            timeout=120,
        )
        if cov.returncode == 0 and coverage_json.is_file():
            data = load_json(coverage_json)
            total = data.get("totals", {})
            by_file = {
                name: {"percent": round(value.get("summary", {}).get("percent_covered", 0), 1)}
                for name, value in data.get("files", {}).items()
                if name.startswith(("api/", "db/"))
            }
            coverage = {
                "status": "measured",
                "percent": round(total.get("percent_covered", 0), 1),
                "files": len(by_file),
                "by_file": by_file,
                "note": "reference only; mutation score is the effectiveness gate",
            }
    except Exception as exc:
        coverage = {"status": "unknown", "error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    finally:
        coverage_data.unlink(missing_ok=True)

    try:
        parsed = parse_junit(junit)
    except Exception as exc:
        EVIDENCE["tests"] = {"status": "fail", "error": f"junit parse: {exc}"}
        return result("fail", f"pytest exit {proc.returncode}; junit unreadable: {exc}")

    marked_examples = 0
    properties = ROOT / "tests" / "test_properties.py"
    if properties.is_file():
        match = re.search(r"max_examples\s*=\s*(\d+)", properties.read_text(encoding="utf-8"))
        marked_examples = int(match.group(1)) if match else 0
    EVIDENCE["tests"] = {
        "status": "pass" if proc.returncode == 0 and not parsed["failures"] and not parsed["errors"] else "fail",
        "total": parsed["total"],
        "failures": parsed["failures"],
        "errors": parsed["errors"],
        "skipped": parsed["skipped"],
        "suites": parsed["suites"],
        "hypothesis_examples": marked_examples,
        "coverage": coverage,
        "command": "coverage run --source=api,db -m pytest -q --junitxml=docs/health/pytest.xml",
        "tail": tail(proc.stdout or proc.stderr),
    }
    if proc.returncode != 0 or parsed["failures"] or parsed["errors"]:
        return result("fail", f"pytest exit {proc.returncode}: {parsed['failures']} failures, {parsed['errors']} errors")
    skipped = f", {parsed['skipped']} skipped" if parsed["skipped"] else ""
    return result("pass", f"{parsed['total']} tests passed{skipped}; coverage {coverage.get('percent', '—')}% (reference)")


def check_behavior() -> tuple[str, str]:
    tests = EVIDENCE.get("tests") or {}
    suites = tests.get("suites", {})
    required = {"test_properties": 5, "test_contract": 5, "test_fault_injection": 6, "test_seed_core": 4}
    issues = []
    for suite, minimum in required.items():
        item = suites.get(suite, {})
        if item.get("total", 0) < minimum:
            issues.append(f"{suite} total {item.get('total', 0)} < {minimum}")
        if item.get("failures") or item.get("errors"):
            issues.append(f"{suite} has failures/errors")
    if tests.get("hypothesis_examples", 0) < 25:
        issues.append("Hypothesis max_examples < 25")
    EVIDENCE["behavior"] = {
        "status": "pass" if not issues else "fail",
        "required": required,
        "suites": {name: suites.get(name, {}) for name in required},
        "issues": issues,
    }
    return result("pass" if not issues else "fail", "; ".join(issues) or "property/contract/fault/seed suites passed")


def _schema_counts() -> tuple[int, int, int]:
    import psycopg

    with psycopg.connect(PLAIN_DATABASE_URL, connect_timeout=5) as conn:
        row = conn.execute(
            """
            SELECT count(*) FILTER (WHERE table_type = 'BASE TABLE'),
                   count(*) FILTER (WHERE table_type = 'VIEW'),
                   count(DISTINCT table_schema)
            FROM information_schema.tables
            WHERE table_schema IN ('public','core','listening','speaking','reading',
                                   'writing','guidance','language','research')
            """
        ).fetchone()
        return int(row[0]), int(row[1]), int(row[2])


def _run_verify_sql() -> None:
    from db.seed_media_manifest import expected_media_counts

    expected_assets, expected_jobs = expected_media_counts()
    psql = shutil.which("psql")
    if psql:
        proc = run(
            [psql, PLAIN_DATABASE_URL, "-v", "ON_ERROR_STOP=1", "-f", str(ROOT / "db/verify.sql")],
            timeout=120,
            env={
                "PGOPTIONS": (
                    f"-c langlab.expected_assets={expected_assets} "
                    f"-c langlab.expected_jobs={expected_jobs}"
                )
            },
        )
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
        conn.execute(f"SET langlab.expected_assets = {expected_assets}")
        conn.execute(f"SET langlab.expected_jobs = {expected_jobs}")
        conn.execute(sql)


def _revisions(text: str) -> set[str]:
    return set(re.findall(r"\b(\d{4}_[a-z0-9_]+)\b", text))


def check_database() -> tuple[str, str]:
    if not MANIFEST.exists():
        return result("fail", "MANIFEST.yaml missing")
    _run_verify_sql()
    tables, views, schemas = _schema_counts()
    if (tables, views, schemas) != (114, 12, 9):
        return result("fail", f"schema inventory is {(tables, views, schemas)}, expected (114, 12, 9)")
    current = run([PYTHON, "-m", "alembic", "current"], timeout=60, env={"DATABASE_URL": DATABASE_URL})
    if current.returncode != 0:
        return result("fail", f"alembic current failed: {first_line(current.stderr)}")
    heads = run([PYTHON, "-m", "alembic", "heads"], timeout=60, env={"DATABASE_URL": DATABASE_URL})
    if heads.returncode != 0:
        return result("fail", f"alembic heads failed: {first_line(heads.stderr)}")
    applied = _revisions(current.stdout)
    head_set = _revisions(heads.stdout)
    if not applied:
        return result("fail", f"database is not stamped at a known migration: {first_line(current.stdout)}")
    if not head_set:
        return result("fail", f"alembic heads returned no revision: {first_line(heads.stdout)}")
    if applied != head_set:
        return result(
            "fail",
            f"database revision {sorted(applied)} is behind head {sorted(head_set)}",
        )
    EVIDENCE["database"] = {
        "status": "pass",
        "tables": tables,
        "views": views,
        "schemas": schemas,
        "alembic": sorted(applied)[0],
    }
    return result(
        "pass",
        f"verify.sql passed; {tables} tables / {views} views / {schemas} schemas; head {sorted(applied)[0]}",
    )


def check_api() -> tuple[str, str]:
    from api.main import app
    from fastapi.testclient import TestClient

    with TestClient(app) as client:
        health = client.get("/health")
        health_body = health.json() if health.status_code == 200 else {}
        if (
            health.status_code != 200
            or health_body.get("tables") != 114
            or health_body.get("views") != 12
            or health_body.get("schemas") != 9
            or not re.fullmatch(r"\d{4}_[a-z0-9_]+", str(health_body.get("schema_version", "")))
        ):
            return result("fail", f"/health -> {health.status_code} {health_body}")
        headers_ok = (
            health.headers.get("x-content-type-options") == "nosniff"
            and bool(health.headers.get("x-request-id"))
            and health.headers.get("cache-control") == "no-store"
        )
        if not headers_ok:
            return result("fail", "security headers missing on /health")
        me = client.get("/api/v1/auth/me")
        if me.status_code != 401 or me.json().get("error", {}).get("code") != "unauthorized":
            return result("fail", f"/api/v1/auth/me -> {me.status_code}, expected 401")
        write = client.post("/api/v1/practice-sessions", json={"mode": "dictation"})
        if write.status_code != 401:
            return result("fail", f"anonymous practice write -> {write.status_code}, expected 401")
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
        player = client.get(f"/api/v1/listening/segments/{segment_id}/player")
        if player.status_code != 200:
            return result("fail", f"listening player -> {player.status_code}")
        player_body = player.json()
        if len(player_body.get("cues", [])) != 66 or player_body.get("levels", {}).get("phenomenon", 0) < 1:
            return result("fail", "listening player is missing cues or phenomenon anchors")
        statuses = {
            domain: client.get(f"/api/v1/{domain}/capabilities").json().get("status")
            for domain in ("listening", "speaking", "reading", "writing", "guidance")
        }
        if statuses != {
            "listening": "mvp",
            "speaking": "mvp",
            "reading": "mvp",
            "writing": "mvp",
            "guidance": "mvp",
        }:
            return result("fail", f"domain capability statuses unexpected: {statuses}")
        knowledge = client.get("/api/v1/guidance/knowledge", params={"limit": 100})
        if knowledge.status_code != 200 or knowledge.json().get("total") != 28:
            return result("fail", f"guidance knowledge -> {knowledge.status_code}")
    EVIDENCE["api"] = {
        "status": "pass",
        "paths": [
            "/health",
            "/api/v1/auth/me (401)",
            "/api/v1/practice-sessions (401)",
            "/api/v1/videos",
            "detail",
            "cues",
            "search",
            "404",
            "/api/v1/listening/segments/{id}/player",
            "/api/v1/{domain}/capabilities",
            "/api/v1/guidance/knowledge",
        ],
    }
    return result("pass", "health, auth 401, videos, cues, search, listening player, 5 domains, 28 knowledge entries, 404 envelope OK")


def check_secrets() -> tuple[str, str]:
    proc = run([PYTHON, str(ROOT / "scripts/scan_secrets.py")], timeout=120)
    EVIDENCE["secrets"] = {
        "status": "pass" if proc.returncode == 0 else "fail",
        "detail": first_line(proc.stdout) or first_line(proc.stderr),
    }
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
        EVIDENCE["dependencies"] = {"status": "unknown", "detail": "pip-audit timed out"}
        return result("warn", "pip-audit timed out (network/advisory service); rerun make health")
    vulnerabilities = []
    count = 0
    try:
        data = json.loads(proc.stdout)
        count = len(data.get("dependencies", []))
        for dependency in data.get("dependencies", []):
            for vulnerability in dependency.get("vulns", []):
                vulnerabilities.append(f"{dependency['name']} {vulnerability.get('id')}")
    except json.JSONDecodeError:
        pass
    if proc.returncode == 0:
        EVIDENCE["dependencies"] = {"status": "pass", "dependencies": count, "vulnerabilities": []}
        return result("pass", f"no known vulnerabilities across {count} dependencies")
    if vulnerabilities:
        EVIDENCE["dependencies"] = {"status": "fail", "dependencies": count, "vulnerabilities": vulnerabilities}
        return result("fail", "vulnerabilities: " + ", ".join(vulnerabilities[:5]))
    EVIDENCE["dependencies"] = {"status": "unknown", "detail": first_line(proc.stderr or proc.stdout)}
    return result("warn", f"pip-audit unavailable: {first_line(proc.stderr or proc.stdout)}")


def _manifest_roots(manifest: dict) -> list[Path]:
    """Roots that manifest paths may be recorded against (local checkout or CI)."""
    candidates = [ROOT.resolve(), CANONICAL_ROOT.resolve()]
    for key in ("governance", "platform"):
        value = (manifest.get("roots") or {}).get(key)
        if value:
            candidates.append(Path(value).resolve())
    unique: list[Path] = []
    for candidate in candidates:
        if candidate not in unique:
            unique.append(candidate)
    return unique


def _manifest_entry_path(entry: dict, roots: list[Path]) -> Path:
    """Resolve a manifest path inside the active checkout.

    Manifest paths are recorded against the canonical repository root. When the
    gate runs from a git worktree or a CI checkout at another location, map the
    recorded path onto the current ROOT by relative suffix.
    """
    path = Path(entry["path"])
    if not path.is_absolute():
        return ROOT / path
    for base in roots:
        try:
            relative = path.relative_to(base)
        except ValueError:
            continue
        mapped = ROOT / relative
        if mapped.exists():
            return mapped
    return path


def _manifest_paths(manifest: dict, roots: list[Path]) -> set[str]:
    paths: set[str] = set()
    for entry in manifest["files"]:
        paths.add(str(Path(entry["path"]).resolve()))
        paths.add(str(_manifest_entry_path(entry, roots).resolve()))
    return paths


def check_manifest() -> tuple[str, str]:
    manifest = yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))
    if manifest.get("schema") != "langlab-file-governance/v0.1":
        return result("fail", "unexpected MANIFEST schema")
    roots = _manifest_roots(manifest)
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
        path = _manifest_entry_path(entry, roots)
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
            if algorithm == "md5" and hashlib.md5(path.read_bytes()).hexdigest() != expected:
                checksum_mismatch.append(str(path))
    if size_mismatch or checksum_mismatch:
        return result("fail", f"size mismatch={size_mismatch[:3]} checksum mismatch={checksum_mismatch[:3]}")

    if not (ROOT / "file-ledger.html").is_file() or not (ROOT / "MANIFEST.md").is_file():
        return result("fail", "file-ledger.html or MANIFEST.md missing")

    unregistered = []
    git = run(["git", "ls-files"], timeout=30)
    if git.returncode == 0:
        known = _manifest_paths(manifest, roots)
        for relative in git.stdout.splitlines():
            if relative in GENERATED_SKIP or relative.startswith("docs/health/"):
                continue
            if str((ROOT / relative).resolve()) not in known:
                unregistered.append(relative)
    if unregistered:
        return result("fail", f"{len(unregistered)} tracked files not in MANIFEST: {unregistered[:5]}")
    EVIDENCE["manifest"] = {"status": "pass", "entries": len(files), "hashed": checked}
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
        EVIDENCE["git"] = {"status": "fail", "sensitive": sensitive}
        return result("fail", f"sensitive files tracked: {sensitive[:5]}")
    commit = run(["git", "log", "-1", "--format=%h %s"], timeout=30)
    reference = first_line(commit.stdout) or "no commit"
    generated_prefixes = ("docs/health/",)
    generated_files = {"docs/audit/project-audit.html", "docs/index.html", "MANIFEST.md", "file-ledger.html"}
    dirty = []
    generated_dirty = 0
    for line in status.stdout.splitlines():
        relative = line[3:].strip()
        if " -> " in relative:
            relative = relative.split(" -> ")[-1]
        relative = relative.strip('"')
        if relative.startswith(generated_prefixes) or relative in generated_files:
            generated_dirty += 1
        else:
            dirty.append(relative)
    EVIDENCE["git"] = {
        "status": "pass",
        "dirty_files": len(dirty),
        "generated_dirty_files": generated_dirty,
        "last_commit": reference,
    }
    if dirty:
        return result("pass", f"{len(dirty)} uncommitted source change(s) (not a gate failure); last commit {reference}")
    return result("pass", f"clean source tree ({generated_dirty} generated evidence file(s) refreshed); last commit {reference}")


def check_structure() -> tuple[str, str]:
    missing = [relative for relative in STRUCTURE_FILES if not (ROOT / relative).is_file()]
    if missing:
        return result("fail", f"missing: {missing[:5]}")
    try:
        tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        return result("fail", f"pyproject.toml invalid: {exc}")
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    for target in ("health:", "health-full:", "mutation:", "check-checker:", "test:", "lint:"):
        if target not in makefile:
            return result("fail", f"Makefile target missing: {target}")
    workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    if "scripts/healthcheck.py" not in workflow and "make health" not in workflow:
        return result("fail", "CI does not run the healthcheck")
    precommit = (ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    if "scan_secrets.py" not in precommit:
        return result("fail", "pre-commit does not run scan_secrets.py")
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    if "pgvector/pgvector:pg16" not in compose:
        return result("fail", "docker-compose does not pin pgvector/pgvector:pg16")
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    if "USER " not in dockerfile:
        return result("fail", "Dockerfile does not switch to a non-root user")
    EVIDENCE["structure"] = {"status": "pass", "files": len(STRUCTURE_FILES)}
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
    EVIDENCE["security_headers"] = {"status": "pass", "headers": ["nosniff", "DENY", "no-store", "x-request-id"]}
    return result("pass", "headers, request id, error envelope, 1 MiB body cap verified")


def check_data() -> tuple[str, str]:
    import psycopg
    from db.seed_media_manifest import expected_media_counts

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
                WHERE table_schema IN ('public','core','listening','speaking','reading',
                                       'writing','guidance','language','research')
                  AND table_type='BASE TABLE'),
              (SELECT count(*) FROM information_schema.tables
                WHERE table_schema IN ('public','core','listening','speaking','reading',
                                       'writing','guidance','language','research')
                  AND table_type='VIEW'),
              (SELECT count(DISTINCT table_schema) FROM information_schema.tables
                WHERE table_schema IN ('public','core','listening','speaking','reading',
                                       'writing','guidance','language','research'))
            """
        ).fetchone()
        expected = (
            66,
            701,
            275,
            2,
            13,
            *expected_media_counts(),
            3,
            114,
            12,
            9,
        )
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
        unlinked_words, unlinked_occurrences, lemmas, forms = conn.execute(
            """
            SELECT
              (SELECT count(*) FROM words WHERE lemma_id IS NULL OR word_form_id IS NULL),
              (SELECT count(*) FROM word_occurrences WHERE word_form_id IS NULL),
              (SELECT count(*) FROM core.lemmas),
              (SELECT count(*) FROM core.word_forms)
            """
        ).fetchone()
        if unlinked_words or unlinked_occurrences:
            return result(
                "fail",
                f"lexicon links missing: {unlinked_words} words / {unlinked_occurrences} occurrences",
            )
        if lemmas != 275 or forms != 275:
            return result("fail", f"expected 275 lemmas/forms, got {lemmas}/{forms}")
        new_events, missing, core_only, mismatched = conn.execute(
            """
            SELECT
              (SELECT count(*) FROM listening.events WHERE envelope_version = 1),
              (SELECT count(*) FROM listening.events le
                LEFT JOIN core.activity_events ae
                  ON ae.module_id = 'listening' AND ae.session_id = le.session_id
                 AND ae.client_event_id = le.client_event_id
                WHERE le.envelope_version = 1 AND ae.id IS NULL),
              (SELECT count(*) FROM core.activity_events ae
                LEFT JOIN listening.events le
                  ON le.session_id = ae.session_id AND le.client_event_id = ae.client_event_id
                WHERE ae.module_id = 'listening' AND le.id IS NULL),
              (SELECT count(*) FROM listening.events le
                JOIN core.activity_events ae
                  ON ae.module_id = 'listening' AND ae.session_id = le.session_id
                 AND ae.client_event_id = le.client_event_id
                WHERE le.envelope_version = 1 AND (
                  ae.event_type IS DISTINCT FROM le.event_type
                  OR ae.research_id IS DISTINCT FROM le.research_id
                  OR ae.content_item_id IS DISTINCT FROM le.segment_id::text
                  OR ae.content_version_id IS DISTINCT FROM le.content_version_id
                  OR ae.annotation_id IS DISTINCT FROM le.alignment_unit_id::text
                  OR ae.client_ts IS DISTINCT FROM le.client_ts))
            """
        ).fetchone()
        if missing or core_only or mismatched:
            return result(
                "fail",
                f"listening envelope diff: missing={missing} core_only={core_only} mismatched={mismatched}",
            )
    EVIDENCE["data"] = {
        "status": "pass",
        "counts": list(expected),
        "bad_time": 0,
        "bad_word_count": 0,
        "lexicon": {"words": 275, "lemmas": lemmas, "forms": forms, "unlinked": 0},
        "listening_envelope": {
            "new_events": new_events,
            "missing": missing,
            "core_only": core_only,
            "mismatched": mismatched,
        },
    }
    return result("pass", "66 cues / 701 occurrences / 275 words / 13 pauses; timing and FTS invariants hold")


def check_performance() -> tuple[str, str]:
    proc = run([PYTHON, str(ROOT / "scripts/performance_smoke.py")], timeout=180)
    path = SNAPSHOT_DIR / "performance.json"
    if not path.is_file():
        return result("fail", f"performance smoke produced no report (exit {proc.returncode})")
    data = load_json(path)
    endpoints = data.get("endpoints", [])
    ok = (
        proc.returncode == 0
        and data.get("status") == "pass"
        and bool(endpoints)
        and all(item.get("p95_pass") and item.get("status_pass") and item.get("throughput_pass") for item in endpoints)
    )
    EVIDENCE["performance"] = {
        "status": "pass" if ok else "fail",
        "environment": data.get("environment"),
        "samples": data.get("samples_per_endpoint"),
        "min_throughput_rps": data.get("min_throughput_rps"),
        "endpoints": endpoints,
    }
    if not ok:
        return result("fail", f"performance budget missed; see docs/health/performance.json (exit {proc.returncode})")
    worst = max((item["p95_ms"] for item in endpoints), default=0)
    low = min((item["throughput_rps"] for item in endpoints), default=0)
    return result("pass", f"{len(endpoints)} endpoints; worst p95 {worst:.1f} ms; min throughput {low:.1f} rps (local)")


def check_backup() -> tuple[str, str]:
    proc = run([PYTHON, str(ROOT / "scripts/backup_restore_check.py")], timeout=240)
    path = SNAPSHOT_DIR / "backup-restore.json"
    if not path.is_file():
        return result("fail", f"backup restore produced no report (exit {proc.returncode})")
    data = load_json(path)
    ok = (
        proc.returncode == 0
        and data.get("status") == "pass"
        and data.get("verify_sql_passed")
        and not data.get("row_count_mismatches")
        and not data.get("checksum_mismatches")
        and not data.get("missing_tables")
        and not data.get("missing_views")
        and not data.get("view_mismatches")
        and data.get("tables") == 114
        and data.get("views") == 12
        and data.get("schemas") == 9
    )
    EVIDENCE["backup_restore"] = {
        "status": "pass" if ok else "fail",
        "tables": data.get("tables"),
        "views": data.get("views"),
        "schemas": data.get("schemas"),
        "rows": data.get("rows_total"),
        "dump_bytes": data.get("dump_bytes"),
        "rto_seconds": data.get("rto_seconds"),
        "checksum_mismatches": data.get("checksum_mismatches", []),
        "view_mismatches": data.get("view_mismatches", []),
        "verify_sql_passed": data.get("verify_sql_passed"),
        "alembic": data.get("alembic_restored"),
        "restore_mode": data.get("restore_mode"),
        "expected_assets": data.get("expected_assets"),
        "expected_jobs": data.get("expected_jobs"),
    }
    if not ok:
        return result("fail", f"restore mismatch: {data.get('error') or 'see backup-restore.json'}")
    return result(
        "pass",
        f"{data['tables']} tables / {data['views']} views / {data['schemas']} schemas / "
        f"{data['rows_total']} rows restored; checksums match; RTO {data['rto_seconds']}s",
    )


def mutation_inputs() -> dict[str, str]:
    expected_inputs = {}
    cfg = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8")).get("tool", {}).get("mutmut", {})
    for relative in list(cfg.get("source_paths", [])) + list(cfg.get("pytest_add_cli_args_test_selection", [])) + ["pyproject.toml"]:
        if (ROOT / relative).is_file():
            expected_inputs[str(relative)] = sha256(ROOT / relative)
    return expected_inputs


def check_mutation() -> tuple[str, str]:
    path = SNAPSHOT_DIR / "mutation.json"
    if not path.is_file():
        EVIDENCE["mutation"] = {"status": "missing", "score": None}
        return result("fail", "mutation report missing; run make mutation")
    data = load_json(path)
    stale = data.get("inputs") != mutation_inputs()
    score = data.get("score")
    threshold = data.get("threshold", 60.0)
    report_status = data.get("status")
    run_exit_code = data.get("run_exit_code")
    run_ok = report_status == "pass" and run_exit_code == 0
    ok = not stale and run_ok and score is not None and float(score) >= float(threshold)
    EVIDENCE["mutation"] = {
        "status": "pass" if ok else ("stale" if stale else "fail"),
        "score": score,
        "threshold": threshold,
        "target": data.get("target"),
        "killed": data.get("killed"),
        "survived": data.get("survived"),
        "timeout": data.get("timeout"),
        "inputs": data.get("inputs"),
        "survivors_sample": data.get("survivors_sample", []),
        "stale": stale,
        "report_status": report_status,
        "run_exit_code": run_exit_code,
    }
    if stale:
        return result("fail", "mutation report is stale for current sources; run make mutation")
    if not run_ok:
        return result(
            "fail",
            f"mutation run is not a successful measurement (report status={report_status}, "
            f"run_exit_code={run_exit_code}); a failed run cannot pass",
        )
    if score is None or float(score) < float(threshold):
        return result("fail", f"mutation score {score}% < {threshold}%")
    return result("pass", f"{score}% ({data.get('killed')} killed / {data.get('survived')} survived; threshold {threshold}%)")


def check_license() -> tuple[str, str]:
    proc = run([PYTHON, str(ROOT / "scripts/license_inventory.py")], timeout=120)
    path = SNAPSHOT_DIR / "license-inventory.json"
    if not path.is_file():
        return result("warn", f"license inventory missing (exit {proc.returncode})")
    data = load_json(path)
    EVIDENCE["licenses"] = {
        "status": "pass" if not data.get("unknown") else "warn",
        "direct": data.get("direct_dependencies"),
        "counts": data.get("counts"),
        "unknown": len(data.get("unknown", [])),
        "copyleft": len(data.get("copyleft", [])),
        "unknown_names": data.get("unknown", []),
        "copyleft_names": data.get("copyleft", []),
    }
    status = "pass" if not data.get("unknown") else "warn"
    return result(
        status,
        f"{data.get('direct_dependencies')} direct deps; {len(data.get('unknown', []))} unknown; "
        f"{len(data.get('copyleft', []))} copyleft (evidence, not legal advice)",
    )


def check_checker() -> tuple[str, str]:
    proc = run([PYTHON, str(ROOT / "scripts/check_the_checker.py")], timeout=300)
    path = SNAPSHOT_DIR / "check-the-checker.json"
    if not path.is_file():
        return result("fail", f"check-the-checker produced no report (exit {proc.returncode})")
    data = load_json(path)
    ok = (
        proc.returncode == 0
        and data.get("status") == "pass"
        and data.get("baseline_passed")
        and data.get("detected") == data.get("injected")
        and not data.get("hardcoded_pass_findings")
    )
    EVIDENCE["check_the_checker"] = {
        "status": "pass" if ok else "fail",
        "baseline_passed": data.get("baseline_passed"),
        "injected": data.get("injected"),
        "detected": data.get("detected"),
        "detection_rate": data.get("detection_rate"),
        "hardcoded_pass_findings": data.get("hardcoded_pass_findings", []),
        "healthcheck_sha256": data.get("healthcheck_sha256"),
        "cases": data.get("cases", []),
    }
    if not ok:
        return result("fail", f"check-the-checker failed: {data.get('detected')}/{data.get('injected')} detected")
    return result("pass", f"baseline healthy; {data['detected']}/{data['injected']} injected defects detected")


CHECKS = [
    {"id": "docs", "title": "文档完整性 / Docs", "gate": True, "layer": "L0", "func": check_docs},
    {"id": "lint", "title": "静态检查 / Lint", "gate": True, "layer": "L0", "func": check_lint},
    {"id": "tests", "title": "全量测试 / Tests", "gate": True, "layer": "L0", "func": check_tests},
    {"id": "behavior", "title": "性质/契约/故障测试 / Behavior", "gate": True, "layer": "L1", "func": check_behavior},
    {"id": "database", "title": "数据库与迁移 / Database", "gate": True, "layer": "L0", "func": check_database},
    {"id": "api", "title": "API 冒烟 / API", "gate": True, "layer": "L0", "func": check_api},
    {"id": "secrets", "title": "密钥扫描 / Secrets", "gate": True, "layer": "L0", "func": check_secrets},
    {"id": "dependencies", "title": "依赖漏洞 / Dependencies", "gate": False, "layer": "L2", "func": check_dependencies},
    {"id": "manifest", "title": "文件台账 / Manifest", "gate": True, "layer": "L0", "func": check_manifest},
    {"id": "git", "title": "版本库状态 / Git", "gate": False, "layer": "L0", "func": check_git},
    {"id": "structure", "title": "工程骨架 / Structure", "gate": True, "layer": "L0", "func": check_structure},
    {"id": "security", "title": "安全基线 / Security", "gate": True, "layer": "L0", "func": check_security},
    {"id": "data", "title": "数据质量 / Data", "gate": True, "layer": "L0", "func": check_data},
    {"id": "performance", "title": "性能预算 / Performance", "gate": True, "layer": "L2", "func": check_performance},
    {"id": "backup", "title": "备份恢复 / Backup", "gate": True, "layer": "L2", "func": check_backup},
    {"id": "mutation", "title": "变异测试 / Mutation", "gate": True, "layer": "L1/L5", "func": check_mutation},
    {"id": "license", "title": "许可证清单 / Licenses", "gate": False, "layer": "L2", "func": check_license},
    {"id": "checker", "title": "检查检查器 / Check-the-checker", "gate": True, "layer": "L5", "func": check_checker},
]

STATUS_ICON = {"pass": "PASS", "warn": "WARN", "skip": "SKIP", "fail": "FAIL"}


def run_checks(selected: set[str] | None = None) -> list[dict]:
    results = []
    for spec in CHECKS:
        if selected is not None and spec["id"] not in selected:
            continue
        started = time.perf_counter()
        try:
            status, detail = spec["func"]()
        except Exception as exc:
            status, detail = "fail", f"{type(exc).__name__}: {str(exc)[:300]}"
        results.append(
            {
                "id": spec["id"],
                "title": spec["title"],
                "gate": spec["gate"],
                "layer": spec["layer"],
                "status": status,
                "detail": detail,
                "duration_ms": round((time.perf_counter() - started) * 1000, 1),
            }
        )
    return results


def findings_summary() -> dict:
    data = json.loads(FINDINGS.read_text(encoding="utf-8"))
    counts = {"P0": 0, "P1": 0, "P2": 0}
    statuses = {"fixed": 0, "blocked": 0, "planned": 0}
    by_severity_status = {severity: {"fixed": 0, "blocked": 0, "planned": 0} for severity in counts}
    blocked = []
    for finding in data["findings"]:
        severity = finding["severity"]
        status = finding["status"]
        counts[severity] += 1
        statuses[status] += 1
        by_severity_status[severity][status] += 1
        if status == "blocked":
            blocked.append({"id": finding["id"], "title": finding["title"], "reason": finding["blocked_reason"]})
    return {
        "total": len(data["findings"]),
        "counts_by_severity": counts,
        "counts_by_status": statuses,
        "by_severity_status": by_severity_status,
        "blocked": blocked,
    }


def load_blind_spots() -> list[dict]:
    if not BLIND_SPOTS_DOC.is_file():
        return []
    rows = []
    for line in BLIND_SPOTS_DOC.read_text(encoding="utf-8").splitlines():
        if not line.startswith("| BS-"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 7:
            continue
        level = re.search(r"E[0-4]", cells[2])
        rows.append(
            {
                "id": cells[0],
                "area": cells[1],
                "evidence_level": level.group(0) if level else "E0",
                "why": cells[3],
                "risk": cells[4],
                "plan": cells[5],
                "owner": cells[6],
            }
        )
    return rows


ATTRIBUTES = [
    ("FS", "functional_suitability", "功能适合性"),
    ("PE", "performance_efficiency", "性能效率"),
    ("CO", "compatibility", "兼容性"),
    ("UX", "interaction_capability", "交互能力/可用性"),
    ("RE", "reliability", "可靠性"),
    ("SE", "security", "安全性"),
    ("MA", "maintainability", "可维护性"),
    ("PO", "portability", "可移植性"),
]


def load_attributes() -> list[dict]:
    text = SCENARIOS_DOC.read_text(encoding="utf-8") if SCENARIOS_DOC.is_file() else ""
    rows = []
    for prefix, attribute_id, name in ATTRIBUTES:
        statuses = []
        for line in text.splitlines():
            if line.startswith(f"| {prefix}-"):
                if "Verified" in line:
                    statuses.append("verified")
                elif "Partial" in line:
                    statuses.append("partial")
                elif "Not verifiable" in line:
                    statuses.append("not_verifiable")
        if statuses and all(status == "verified" for status in statuses):
            status = "verified"
        elif any(status in ("verified", "partial") for status in statuses):
            status = "partial"
        else:
            status = "not_verifiable"
        rows.append(
            {
                "id": attribute_id,
                "name": name,
                "verified": statuses.count("verified"),
                "partial": statuses.count("partial"),
                "not_verifiable": statuses.count("not_verifiable"),
                "status": status,
            }
        )
    return rows


def production_evidence() -> dict:
    items = [
        {"id": "PE-01", "name": "生产部署", "level": "E0", "status": "none", "detail": "无生产环境，仅有本地/CI 路径"},
        {"id": "PE-02", "name": "真实用户流量", "level": "E0", "status": "none", "detail": "无真实用户；测试使用合成 Segment 01"},
        {"id": "PE-03", "name": "生产 SLO/错误预算", "level": "E0", "status": "none", "detail": "无 SLI/遥测，本地 p95 不冒充生产"},
        {"id": "PE-04", "name": "学习效果", "level": "E0", "status": "none", "detail": "无前测/后测、留存或对照数据"},
        {"id": "PE-05", "name": "线上事故复盘", "level": "E0", "status": "none", "detail": "无生产事故与恢复记录"},
        {"id": "PE-06", "name": "真实邮件/OIDC/对象存储", "level": "E0", "status": "none", "detail": "外部集成尚未联调"},
    ]
    e4 = sum(1 for item in items if item["level"] == "E4")
    return {
        "status": "NONE" if e4 == 0 else "PARTIAL",
        "e4_count": e4,
        "items": items,
        "note": "本地/CI 证据不等于生产证据；E4 为 0。",
    }


def build_confidence(results: list[dict], evidence: dict, blind: list[dict], gate_fail: bool) -> dict:
    mutation = evidence.get("mutation", {})
    behavior = evidence.get("behavior", {})
    secrets = evidence.get("secrets", {})
    dependencies = evidence.get("dependencies", {})
    security = evidence.get("security_headers", {})
    performance = evidence.get("performance", {})
    backup = evidence.get("backup_restore", {})
    licenses = evidence.get("licenses", {})

    mutation_score = float(mutation.get("score") or 0)
    behavior_ok = behavior.get("status") == "pass"
    test_score = round(0.6 * min(100, mutation_score / 75 * 100) + 0.4 * (100 if behavior_ok else 0))
    test_level = "E2" if mutation.get("status") == "pass" and behavior_ok else "E1"

    security_points = 0
    security_points += 25 if secrets.get("status") == "pass" else 0
    security_points += 20 if dependencies.get("status") == "pass" else 0
    security_points += 15 if security.get("status") == "pass" else 0
    security_points += 20 if behavior_ok else 0
    unknown_ratio = licenses.get("unknown", 0) / max(licenses.get("direct") or 1, 1)
    security_points += round(20 * (1 - min(unknown_ratio, 1)))
    authz_blocked = any(item.get("id") == "P0-05" for item in findings_summary()["blocked"])
    security_score = min(security_points, 55 if authz_blocked else 100)
    security_level = "E2" if security.get("status") == "pass" else "E1"

    reliability_score = 0
    reliability_score += 40 if performance.get("status") == "pass" else 0
    reliability_score += 30 if backup.get("status") == "pass" else 0
    reliability_score += 30 if behavior_ok else 0
    reliability_level = "E2" if performance.get("status") == "pass" and backup.get("status") == "pass" else "E1"

    structure = evidence.get("structure", {})
    delivery_score = (40 if structure.get("status") == "pass" else 0) + 20 + 20
    delivery_level = "E1"

    dimensions = [
        {
            "id": "test_effectiveness",
            "name": "测试有效性",
            "weight": 0.25,
            "score": test_score,
            "evidence_level": test_level,
            "reason": f"mutation {mutation_score}% / threshold {mutation.get('threshold', 60)}%; behavior {behavior.get('status')}",
        },
        {
            "id": "security",
            "name": "安全",
            "weight": 0.20,
            "score": security_score,
            "evidence_level": security_level,
            "reason": f"secrets={secrets.get('status')} deps={dependencies.get('status')} headers={security.get('status')} authz_blocked={authz_blocked}",
        },
        {
            "id": "reliability_performance",
            "name": "可靠性与性能",
            "weight": 0.20,
            "score": reliability_score,
            "evidence_level": reliability_level,
            "reason": f"performance={performance.get('status')} backup={backup.get('status')} fault={behavior.get('status')}",
        },
        {
            "id": "delivery_operations",
            "name": "交付与运行",
            "weight": 0.15,
            "score": delivery_score,
            "evidence_level": delivery_level,
            "reason": "CI/容器/运行手册存在；无生产部署、SLO、DORA 数据",
        },
        {
            "id": "product_learning",
            "name": "产品与学习",
            "weight": 0.20,
            "score": 0,
            "evidence_level": "E0",
            "reason": "无真实用户、留存、学习增益或 LLM 评测",
        },
    ]
    raw = round(sum(item["weight"] * item["score"] for item in dimensions), 1)
    caps = [
        {"cap": 79, "reason": "无生产证据（E4=0）"},
        {"cap": 69, "reason": "无独立 E3 证据；复核为同仓库脚本"},
    ]
    if any(item.get("severity") == "P0" for item in findings_summary()["blocked"]):
        caps.append({"cap": 59, "reason": "存在 blocked P0 决策项"})
    if any(item.get("evidence_level") == "E0" for item in dimensions if item["id"] in ("product_learning", "security")):
        caps.append({"cap": 49, "reason": "关键维度为 E0（产品/学习或安全授权）"})
    if gate_fail:
        caps.append({"cap": 0, "reason": "Gate FAIL"})
    score = round(min(raw, min(item["cap"] for item in caps)))
    level = "Low" if score < 40 else "Medium" if score < 70 else "High"
    if gate_fail:
        level = "None"
    return {
        "score": score,
        "level": level,
        "raw": raw,
        "cap": min(item["cap"] for item in caps),
        "caps": caps,
        "dimensions": dimensions,
        "formula": "raw = Σ(weight_i × dimension_score_i); score = min(raw, cap); caps justified in docs/quality/health-framework-v2.md",
        "note": "Confidence describes evidence strength, not product quality. No single health score.",
    }


def read_history() -> list[dict]:
    if not SNAPSHOT.is_file():
        return []
    try:
        data = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    history = data.get("history", [])
    return [item for item in history if "confidence" in item]


def build_snapshot(results: list[dict], findings: dict, review: dict | None = None) -> dict:
    gate_checks = [item for item in results if item.get("gate")]
    failed = [item for item in gate_checks if item.get("status") != "pass"]
    gate = {
        "status": "PASS" if gate_checks and not failed else "FAIL",
        "total": len(gate_checks),
        "passed": len(gate_checks) - len(failed),
        "failed": [{"id": item["id"], "detail": item["detail"]} for item in failed],
    }
    blind = load_blind_spots()
    confidence = build_confidence(results, EVIDENCE, blind, gate["status"] == "FAIL")
    generated_at = datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
    history = read_history()
    history.append(
        {
            "generated_at": generated_at,
            "gate": gate["status"],
            "confidence": confidence["score"],
            "confidence_level": confidence["level"],
            "production_evidence": production_evidence()["status"],
            "gate_passed": gate["passed"],
            "gate_total": gate["total"],
        }
    )
    history = history[-60:]

    parsed = urlparse(PLAIN_DATABASE_URL)
    safe_database = f"{parsed.scheme}://{parsed.hostname or ''}{parsed.path}"
    evidence = dict(EVIDENCE)
    if review is not None:
        evidence["independent_review"] = {
            "status": review.get("status"),
            "checks": len(review.get("checks", [])),
            "mismatches": len(review.get("mismatches", [])),
            "independence": review.get("independence"),
            "manual": review.get("manual"),
            "warnings": review.get("warnings", []),
        }
    return {
        "schema": "langlab-health/v2",
        "generated_at": generated_at,
        "environment": {
            "python": sys.version.split()[0],
            "database": safe_database,
            "git_commit": first_line(run(["git", "log", "-1", "--format=%h"], timeout=30).stdout) or None,
            "scope": "local synthetic Segment 01; no production",
        },
        "gate": gate,
        "confidence": confidence,
        "production_evidence": production_evidence(),
        "blind_spots": blind,
        "quality_attributes": load_attributes(),
        "evidence": evidence,
        "findings": findings,
        "checks": results,
        "history": history,
        "method": {
            "layers": ["L0 Gate", "L1 Behavior", "L2 Quality attributes", "L3 Runtime/Delivery", "L4 Product/Learning", "L5 Independent/Adversarial"],
            "evidence_levels": {
                "E0": "none / claim only",
                "E1": "static or single-person",
                "E2": "local reproducible automated evidence",
                "E3": "independent or replicated",
                "E4": "production",
            },
            "docs": [
                "docs/quality/health-framework-v2.md",
                "docs/quality/metrics-catalog.md",
                "docs/quality/quality-attribute-scenarios.md",
                "docs/quality/blind-spots.md",
            ],
        },
    }


def review_check(review: dict, duration_ms: float) -> dict:
    ok = review.get("status") == "pass"
    return {
        "id": "review",
        "title": "独立复核 / Independent review",
        "gate": True,
        "layer": "L5",
        "status": "pass" if ok else "fail",
        "detail": f"{len(review.get('checks', []))} checks; {len(review.get('mismatches', []))} mismatch(es); "
        f"independence=scripted same-repo",
        "duration_ms": duration_ms,
    }


def run_review(snapshot: dict) -> dict:
    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    temporary = SNAPSHOT_DIR / ".provisional-snapshot.json"
    temporary.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    started = time.perf_counter()
    try:
        proc = run(
            [
                PYTHON,
                str(ROOT / "scripts/independent_review.py"),
                "--snapshot",
                str(temporary),
                "--skip-dashboard",
            ],
            timeout=180,
        )
        path = SNAPSHOT_DIR / "independent-review.json"
        if path.is_file():
            data = load_json(path)
            data["duration_ms"] = round((time.perf_counter() - started) * 1000, 1)
            data["exit_code"] = proc.returncode
            return data
        return {
            "status": "fail",
            "checks": [],
            "mismatches": [{"id": "runner", "detail": f"no report (exit {proc.returncode})"}],
            "independence": "scripted",
            "manual": {"completed": False},
            "duration_ms": round((time.perf_counter() - started) * 1000, 1),
        }
    finally:
        temporary.unlink(missing_ok=True)


def write_snapshot(snapshot: dict) -> None:
    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    temporary = SNAPSHOT.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(SNAPSHOT)

    gate = snapshot["gate"]
    confidence = snapshot["confidence"]
    production = snapshot["production_evidence"]
    blind = snapshot["blind_spots"]
    lines = [
        "# LangLab Health Snapshot v2",
        "",
        f"- Generated: `{snapshot['generated_at']}`",
        f"- Gate: **{gate['status']}** ({gate['passed']}/{gate['total']} gate checks passed)",
        f"- Quality Confidence: **{confidence['score']}/100 · {confidence['level']}** "
        f"(raw {confidence['raw']}, cap {confidence['cap']}) — evidence confidence, not product quality",
        f"- Production Evidence: **{production['status']}** (E4={production['e4_count']})",
        f"- Known Blind Spots: **{len(blind)}**",
        "",
        "## Gate checks",
        "",
        "| Check | Layer | Status | Detail |",
        "| --- | --- | --- | --- |",
    ]
    for item in snapshot["checks"]:
        if not item["gate"]:
            continue
        detail = item["detail"].replace("|", "\\|")
        lines.append(f"| {item['title']} | {item['layer']} | {item['status']} | {detail} |")
    lines.extend(["", "## Evidence", "", "| Evidence | Status | Value |", "| --- | --- | --- |"])
    for key, value in snapshot["evidence"].items():
        if isinstance(value, dict):
            summary = value.get("score", value.get("status", "—"))
            extra = ""
            if key == "performance":
                summary = "pass" if value.get("status") == "pass" else value.get("status")
                extra = f"{len(value.get('endpoints', []))} endpoints"
            elif key == "backup_restore":
                extra = f"{value.get('tables', '—')} tables / {value.get('rows', '—')} rows"
            elif key == "tests":
                extra = f"{value.get('total', '—')} tests"
            elif key == "mutation":
                extra = f"{value.get('killed', '—')} killed / {value.get('survived', '—')} survived"
            elif key == "check_the_checker":
                extra = f"{value.get('detected', '—')}/{value.get('injected', '—')} detected"
            lines.append(f"| {key} | {summary} | {extra} |")
    lines.extend(
        [
            "",
            "## Known blind spots",
            "",
            "| ID | Area | Evidence | Risk |",
            "| --- | --- | --- | --- |",
        ]
    )
    for item in blind:
        lines.append(f"| {item['id']} | {item['area']} | {item['evidence_level']} | {item['risk']} |")
    findings = snapshot["findings"]
    lines.extend(
        [
            "",
            f"Findings: {findings['counts_by_status']['fixed']} fixed, "
            f"{findings['counts_by_status']['blocked']} blocked, "
            f"{findings['counts_by_status']['planned']} planned.",
            "",
            "Run `make health` to refresh this snapshot and `docs/audit/project-audit.html`.",
            "",
        ]
    )
    SUMMARY.write_text("\n".join(lines), encoding="utf-8")


def print_results(snapshot: dict, subset: bool = False) -> None:
    gate = snapshot["gate"]
    confidence = snapshot["confidence"]
    production = snapshot["production_evidence"]
    label = "subset" if subset else "v2"
    print(f"LangLab health {label}: Gate {gate['status']} ({gate['passed']}/{gate['total']} gate checks)")
    if not subset:
        print(
            f"  Confidence {confidence['score']}/100 [{confidence['level']}] · raw {confidence['raw']} · "
            f"cap {confidence['cap']} (evidence strength, not quality)"
        )
        print(f"  Production evidence: {production['status']} (E4={production['e4_count']})")
        print(f"  Blind spots: {len(snapshot['blind_spots'])}")
    for item in snapshot["checks"]:
        marker = "GATE" if item["gate"] else "info"
        print(f"  [{STATUS_ICON[item['status']]:4}] {item['id']:12} {marker} {item['detail']}")
    if not subset:
        evidence = snapshot["evidence"]
        mutation = evidence.get("mutation", {})
        performance = evidence.get("performance", {})
        backup = evidence.get("backup_restore", {})
        checker = evidence.get("check_the_checker", {})
        tests = evidence.get("tests", {})
        if performance.get("endpoints"):
            worst = max(item["p95_ms"] for item in performance["endpoints"])
            print(f"  evidence: mutation {mutation.get('score')}% · tests {tests.get('total')} · worst p95 {worst:.1f} ms · "
                  f"restore {backup.get('rto_seconds')}s · checker {checker.get('detected')}/{checker.get('injected')}")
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
            print(f"{spec['id']:12} {spec['layer']:5} {'GATE' if spec['gate'] else 'info':4} {spec['title']}")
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
    if selected is not None:
        snapshot = build_snapshot(results, findings)
        if args.json:
            print(json.dumps(snapshot, ensure_ascii=False, indent=2))
        else:
            print(f"LangLab check subset: {', '.join(sorted(selected))}")
            for item in snapshot["checks"]:
                print(f"  [{STATUS_ICON[item['status']]:4}] {item['id']:12} {item['detail']}")
        return 1 if any(item["status"] == "fail" for item in results) else 0

    provisional = build_snapshot(results, findings)
    review = run_review(provisional)
    results.append(review_check(review, review.get("duration_ms", 0)))
    snapshot = build_snapshot(results, findings, review=review)
    write_snapshot(snapshot)
    if args.json:
        print(json.dumps(snapshot, ensure_ascii=False, indent=2))
    else:
        print_results(snapshot)
        print(f"snapshot: {SNAPSHOT.relative_to(ROOT)}")
    return 0 if snapshot["gate"]["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
