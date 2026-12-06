"""Governance invariants: docs, findings registry, manifest, repo hygiene."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest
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
    assert checked >= 10


def test_license_is_proprietary_with_placeholder_holder():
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
