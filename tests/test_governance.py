"""Governance invariants: docs, findings registry, manifest, repo hygiene."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest
import scripts.check_the_checker as checker
import scripts.healthcheck as healthcheck
import scripts.run_mutation as run_mutation
import yaml

pytestmark = pytest.mark.governance

ROOT = Path(__file__).resolve().parents[1]

REQUIRED_DOCS = [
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
    "docs/legal/privacy-notice-draft.md",
    "docs/legal/beta-terms-draft.md",
    "docs/legal/copyright-takedown.md",
    "docs/legal/third-party-content-policy.md",
    "docs/engineering/coding-standards.md",
    "docs/engineering/testing-strategy.md",
    "docs/engineering/git-workflow.md",
    "docs/engineering/release-process.md",
    "docs/engineering/environments.md",
    "docs/engineering/merge-process.md",
    "docs/runbooks/rollback.md",
    "docs/releases/v0.11.0.md",
    "docs/releases/v0.10.0.md",
    "docs/releases/v0.9.0.md",
    "docs/releases/v0.8.0.md",
    "docs/releases/v0.7.0.md",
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
    "docs/audit/secret-history-scan.md",
    "docs/audit/project-audit.html",
    "docs/health/health-snapshot.json",
    ".github/workflows/ci.yml",
    ".github/pull_request_template.md",
    "alembic.ini",
    "migrations/versions/0001_baseline.py",
    "migrations/versions/0002_auth_identity.py",
    "scripts/healthcheck.py",
    "scripts/scan_secrets.py",
    "scripts/build_audit_dashboard.py",
    "scripts/local_up.sh",
    "scripts/pre_merge_check.sh",
    "Dockerfile",
    "docker-compose.yml",
    "Makefile",
    "pyproject.toml",
    ".env.example",
]


@pytest.mark.parametrize("relative", REQUIRED_DOCS)
def test_required_file_exists(relative):
    path = ROOT / relative
    assert path.is_file(), f"missing required file: {relative}"
    assert path.stat().st_size > 0, f"empty required file: {relative}"


def test_findings_registry():
    data = json.loads((ROOT / "docs/audit/findings.json").read_text(encoding="utf-8"))
    assert data["schema"] == "langlab-findings/v1"
    assert data["baseline_score"] == 37
    findings = data["findings"]
    assert len(findings) == 37

    counts = {"P0": 0, "P1": 0, "P2": 0}
    statuses = {"fixed": 0, "blocked": 0, "planned": 0}
    ids = set()
    for finding in findings:
        assert finding["id"] not in ids
        ids.add(finding["id"])
        counts[finding["severity"]] += 1
        statuses[finding["status"]] += 1
        assert finding["owner_role"]
        assert finding["acceptance"]
        if finding["status"] == "fixed":
            assert finding["verified_by"], finding["id"]
        if finding["status"] == "blocked":
            assert finding["blocked_reason"], finding["id"]
    assert counts == {"P0": 10, "P1": 16, "P2": 11}
    assert statuses == {"fixed": 26, "blocked": 1, "planned": 10}
    assert all(finding["status"] != "planned" for finding in findings if finding["severity"] in {"P0", "P1"})


def test_manifest_entries_are_consistent():
    manifest = yaml.safe_load((ROOT / "MANIFEST.yaml").read_text(encoding="utf-8"))
    files = manifest["files"]
    assert manifest["schema"] == "langlab-file-governance/v0.1"
    assert len(files) == manifest["totals"]["total_files"]
    assert len({entry["id"] for entry in files}) == len(files)
    assert len({entry["path"] for entry in files}) == len(files)
    for entry in files:
        assert entry.get("checksum", "").split(":")[0] in {"md5", "sha256"}
        assert entry.get("owner")
        assert entry.get("status")
        if entry["scope"] == "project" and Path(entry["path"]).exists():
            path = Path(entry["path"])
            assert path.stat().st_size == entry["size_bytes"], entry["path"]


def test_manifest_checksums_for_small_text_files():
    manifest = yaml.safe_load((ROOT / "MANIFEST.yaml").read_text(encoding="utf-8"))
    checked = 0
    for entry in manifest["files"]:
        if entry["scope"] != "project":
            continue
        path = Path(entry["path"])
        if not path.is_file() or path.stat().st_size > 1_000_000:
            continue
        algorithm, _, expected = entry["checksum"].partition(":")
        if algorithm != "md5":
            continue
        actual = hashlib.md5(path.read_bytes()).hexdigest()
        assert actual == expected, entry["path"]
        checked += 1
    if checked == 0:
        pytest.skip("project-scope files (external media-lab) are absent in this environment")
    assert checked >= 10


def test_manifest_paths_follow_active_worktree(monkeypatch, tmp_path):
    canonical = (tmp_path / "langlab").resolve()
    worktree = (tmp_path / "worktrees" / "feature").resolve()
    (canonical / "web").mkdir(parents=True)
    (worktree / "web").mkdir(parents=True)
    (worktree / "web" / "new.ts").write_text("branch", encoding="utf-8")

    monkeypatch.setattr(healthcheck, "ROOT", worktree)
    monkeypatch.setattr(healthcheck, "CANONICAL_ROOT", canonical)
    roots = [canonical, worktree]
    entry = {"path": str(canonical / "web" / "new.ts")}
    assert healthcheck._manifest_entry_path(entry, roots) == worktree / "web" / "new.ts"
    assert str((worktree / "web" / "new.ts").resolve()) in healthcheck._manifest_paths({"files": [entry]}, roots)

    missing = {"path": str(canonical / "web" / "absent.ts")}
    assert healthcheck._manifest_entry_path(missing, roots) == Path(missing["path"])


def test_manifest_paths_resolve_recorded_canonical_root(monkeypatch, tmp_path):
    recorded = (tmp_path / "recorded").resolve()
    checkout = (tmp_path / "checkout").resolve()
    (checkout / "web").mkdir(parents=True)
    (checkout / "web" / "app.ts").write_text("ci", encoding="utf-8")

    monkeypatch.setattr(healthcheck, "ROOT", checkout)
    monkeypatch.setattr(healthcheck, "CANONICAL_ROOT", checkout)
    manifest = {
        "roots": {"governance": str(recorded), "platform": str(recorded)},
        "files": [{"path": str(recorded / "web" / "app.ts")}],
    }
    roots = healthcheck._manifest_roots(manifest)
    assert healthcheck._manifest_entry_path(manifest["files"][0], roots) == checkout / "web" / "app.ts"
    assert str((checkout / "web" / "app.ts").resolve()) in healthcheck._manifest_paths(manifest, roots)


def test_checker_fixture_rewrites_canonical_manifest(monkeypatch, tmp_path):
    canonical = (tmp_path / "langlab").resolve()
    worktree = (tmp_path / "worktrees" / "feature").resolve()
    fixture = (tmp_path / "fixture").resolve()
    worktree.mkdir(parents=True)
    fixture.mkdir()
    (worktree / "branch.txt").write_text("branch", encoding="utf-8")

    external = {"path": "/data/shared/media-lab/src/video_raw.m4s"}
    payload = {
        "files": [
            {"path": str(canonical / "shared.txt")},
            {"path": str(worktree / "branch.txt")},
            external,
        ]
    }
    manifest = fixture / "MANIFEST.yaml"
    manifest.write_text(yaml.safe_dump(payload), encoding="utf-8")

    monkeypatch.setattr(checker, "ROOT", worktree)
    monkeypatch.setattr(checker, "CANONICAL_ROOT", canonical)
    checker.rewrite_manifest(fixture)

    paths = [entry["path"] for entry in yaml.safe_load(manifest.read_text(encoding="utf-8"))["files"]]
    assert paths == [str(fixture / "shared.txt"), str(fixture / "branch.txt"), external["path"]]


def test_license_is_proprietary():
    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "All rights reserved" in license_text
    assert "PROPRIETARY" in license_text
    assert "Copyright Holder — to be confirmed" in license_text
    assert "third-party" in license_text.lower()


def test_gitignore_covers_sensitive_artifacts():
    patterns = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for expected in ["cookies*.txt", "*_url.txt", "playurl*.json", ".env", "*.key"]:
        assert expected in patterns
    assert "!.env.example" in patterns


def test_no_fake_issue_template_links():
    config = (ROOT / ".github/ISSUE_TEMPLATE/config.yml").read_text(encoding="utf-8")
    assert "example.invalid" not in config


def test_docs_do_not_reference_fake_hosts():
    offenders = []
    for path in (ROOT / "docs").rglob("*.md"):
        if "example.invalid" in path.read_text(encoding="utf-8", errors="ignore"):
            offenders.append(str(path.relative_to(ROOT)))
    assert offenders == []


def test_mutation_gate_rejects_failed_run(monkeypatch, tmp_path):
    monkeypatch.setattr(healthcheck, "SNAPSHOT_DIR", tmp_path)
    monkeypatch.setattr(healthcheck, "mutation_inputs", lambda: {})
    report = {
        "schema": "langlab-mutation/v1",
        "status": "pass",
        "run_exit_code": 1,
        "score": 99.0,
        "threshold": 60.0,
        "inputs": {},
    }
    (tmp_path / "mutation.json").write_text(json.dumps(report), encoding="utf-8")
    status, detail = healthcheck.check_mutation()
    assert status == "fail"
    assert "run_exit_code=1" in detail


def test_mutation_gate_rejects_failed_measurement_status(monkeypatch, tmp_path):
    monkeypatch.setattr(healthcheck, "SNAPSHOT_DIR", tmp_path)
    monkeypatch.setattr(healthcheck, "mutation_inputs", lambda: {})
    report = {
        "schema": "langlab-mutation/v1",
        "status": "fail",
        "run_exit_code": 0,
        "score": 99.0,
        "threshold": 60.0,
        "inputs": {},
    }
    (tmp_path / "mutation.json").write_text(json.dumps(report), encoding="utf-8")
    status, detail = healthcheck.check_mutation()
    assert status == "fail"
    assert "status=fail" in detail


def test_mutation_gate_accepts_successful_measurement(monkeypatch, tmp_path):
    monkeypatch.setattr(healthcheck, "SNAPSHOT_DIR", tmp_path)
    monkeypatch.setattr(healthcheck, "mutation_inputs", lambda: {})
    report = {
        "schema": "langlab-mutation/v1",
        "status": "pass",
        "run_exit_code": 0,
        "score": 78.8,
        "threshold": 60.0,
        "killed": 171,
        "survived": 46,
        "inputs": {},
    }
    (tmp_path / "mutation.json").write_text(json.dumps(report), encoding="utf-8")
    status, detail = healthcheck.check_mutation()
    assert status == "pass"
    assert "78.8%" in detail


def test_failed_mutation_run_does_not_reuse_old_stats(monkeypatch, tmp_path):
    out = tmp_path / "mutation.json"
    stats = tmp_path / "mutmut-cicd-stats.json"
    stats.write_text(json.dumps({"killed": 999, "survived": 0, "timeout": 0}), encoding="utf-8")
    out.write_text(
        json.dumps(
            {
                "schema": "langlab-mutation/v1",
                "status": "pass",
                "run_exit_code": 1,
                "score": 99.0,
                "threshold": 60.0,
                "inputs": {},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(run_mutation, "OUT", out)
    monkeypatch.setattr(run_mutation, "STATS", stats)
    monkeypatch.setattr(run_mutation, "inputs", lambda: {})
    calls: list[list[str]] = []

    def fake_run(cmd, timeout):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 1, stdout="alembic upgrade head failed", stderr="")

    monkeypatch.setattr(run_mutation, "run", fake_run)
    monkeypatch.setattr(sys, "argv", ["run_mutation.py", "--if-stale"])

    assert run_mutation.main() == 1
    result = json.loads(out.read_text(encoding="utf-8"))
    assert result["status"] == "fail"
    assert result["score"] is None
    assert result["run_exit_code"] == 1
    assert "killed" not in result
    assert len(calls) == 1 and "run" in calls[0]
