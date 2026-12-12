#!/usr/bin/env python3
"""Check the checker: inject known defects and require healthcheck to fail.

The real repository is copied to a temporary directory (without .git, mutants,
backups or caches). Manifest paths are rewritten to the fixture so the manifest
check is isolated. We then run selected healthcheck checks against the fixture:

1. baseline must pass;
2. each injected defect must make the selected check fail;
3. a static scan rejects check functions that return PASS without any call.

Writes docs/health/check-the-checker.json. This is a meta-check: it never
touches the real database or working tree.
"""

from __future__ import annotations

import argparse
import ast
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

import yaml

ROOT = Path(__file__).resolve().parents[1]


def _canonical_root(root: Path) -> Path:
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


CANONICAL_ROOT = _canonical_root(ROOT)
HEALTHCHECK = ROOT / "scripts" / "healthcheck.py"
DEFAULT_OUT = ROOT / "docs" / "health" / "check-the-checker.json"
PYTHON = sys.executable
IGNORE = shutil.ignore_patterns(
    ".git",
    "mutants",
    ".mutmut-cache",
    ".backups",
    "__pycache__",
    "*.pyc",
    ".pytest_cache",
    ".ruff_cache",
    "node_modules",
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_health(root: Path, only: str, timeout: int = 180) -> subprocess.CompletedProcess:
    env = {**os.environ, "LANGLAB_ROOT": str(root)}
    return subprocess.run(
        [PYTHON, str(root / "scripts" / "healthcheck.py"), "--only", only],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
    )


def rewrite_manifest(fixture: Path) -> None:
    manifest = fixture / "MANIFEST.yaml"
    data = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    bases = [ROOT.resolve(), CANONICAL_ROOT.resolve()]
    for value in (data.get("roots") or {}).values():
        if value:
            bases.append(Path(value).resolve())
    for entry in data.get("files", []):
        path = Path(entry["path"])
        if not path.is_absolute():
            continue
        for base in bases:
            try:
                relative = path.relative_to(base)
            except ValueError:
                continue
            entry["path"] = str(fixture / relative)
            break
    manifest.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")


def static_scan() -> list[dict]:
    tree = ast.parse(HEALTHCHECK.read_text(encoding="utf-8"))
    findings = []
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef) or not node.name.startswith("check_"):
            continue
        calls = [child for child in ast.walk(node) if isinstance(child, ast.Call)]
        if not calls:
            findings.append({"function": node.name, "reason": "no call; could return PASS without evidence"})
    return findings


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--keep", action="store_true", help="keep the fixture for debugging")
    args = parser.parse_args()

    started = time.perf_counter()
    static_findings = static_scan()
    fixture_parent = Path(tempfile.mkdtemp(prefix="langlab-checker-"))
    fixture = fixture_parent / "repo"
    shutil.copytree(ROOT, fixture, ignore=IGNORE)
    rewrite_manifest(fixture)

    cases: list[dict] = []
    try:
        baseline = run_health(fixture, "docs,manifest,structure,secrets,lint")
        baseline_ok = baseline.returncode == 0
        cases.append(
            {
                "id": "baseline",
                "check": "docs,manifest,structure,secrets,lint",
                "injection": "none (fixture must be healthy)",
                "expected": "pass",
                "actual": "pass" if baseline_ok else "fail",
                "detected": baseline_ok,
                "exit_code": baseline.returncode,
                "duration_ms": 0,
                "output_tail": (baseline.stdout or baseline.stderr).strip().splitlines()[-3:],
            }
        )

        def inject(case_id: str, check: str, path: str, action: str, payload: bytes | None = None) -> None:
            target = fixture / path
            original = target.read_bytes() if target.exists() else None
            started_case = time.perf_counter()
            try:
                if action == "delete":
                    target.unlink()
                elif action == "write":
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(payload or b"")
                elif action == "append":
                    target.write_bytes((original or b"") + (payload or b""))
                elif action == "tamper_manifest":
                    data = yaml.safe_load(target.read_text(encoding="utf-8"))
                    readme = str(fixture / "README.md")
                    for entry in data["files"]:
                        if entry.get("scope") == "platform" and str(entry["path"]) == readme:
                            entry["size_bytes"] = int(entry["size_bytes"]) + 1
                            break
                    else:
                        raise SystemExit("tamper target not found: platform README.md")
                    target.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
                else:
                    raise ValueError(action)
                proc = run_health(fixture, check)
                output = (proc.stdout or proc.stderr).strip().splitlines()
                detected = proc.returncode != 0
                cases.append(
                    {
                        "id": case_id,
                        "check": check,
                        "injection": f"{action} {path}",
                        "expected": "fail",
                        "actual": "fail" if detected else "pass",
                        "detected": detected,
                        "exit_code": proc.returncode,
                        "duration_ms": round((time.perf_counter() - started_case) * 1000, 1),
                        "output_tail": output[-3:],
                    }
                )
            finally:
                if original is None:
                    target.unlink(missing_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(original)

        inject("missing_required_doc", "docs", "docs/product/vision.md", "delete")
        inject("empty_required_doc", "docs", "CONTRIBUTING.md", "write", b"")
        inject("missing_quality_doc", "docs", "docs/quality/blind-spots.md", "delete")
        inject("manifest_hash_tamper", "manifest", "MANIFEST.yaml", "tamper_manifest")
        inject("missing_makefile", "structure", "Makefile", "delete")
        inject("fake_cookie_secret", "secrets", "cookies.txt", "write", b"SESS" b"DATA=" + b"abcdef1234567890\n")
        inject("syntax_error", "lint", "api/security.py", "append", b"\n\ndef broken(:\n")
    finally:
        if args.keep:
            print(f"fixture kept: {fixture}")
        else:
            shutil.rmtree(fixture_parent, ignore_errors=True)

    injections = [case for case in cases if case["id"] != "baseline"]
    detected = sum(1 for case in injections if case["detected"])
    result = {
        "schema": "langlab-check-the-checker/v1",
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "healthcheck_sha256": sha256(HEALTHCHECK),
        "fixture": "temp copy without .git/mutants/backups/caches; manifest paths rewritten",
        "baseline_passed": cases[0]["detected"],
        "cases": cases,
        "injected": len(injections),
        "detected": detected,
        "detection_rate": round(100 * detected / len(injections), 1) if injections else 0,
        "hardcoded_pass_findings": static_findings,
        "status": "pass" if cases[0]["detected"] and detected == len(injections) and not static_findings else "fail",
        "duration_seconds": round(time.perf_counter() - started, 2),
        "limitations": "Static/structural/secrets/lint checks only; DB/API defects are covered by fault injection and review.",
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"check-the-checker: {result['status']} · baseline={'pass' if cases[0]['detected'] else 'fail'} · detected {detected}/{len(injections)}")
    for case in cases:
        print(f"  [{'DETECTED' if case['detected'] else 'MISSED':8}] {case['id']:24} {case['actual']}")
    if static_findings:
        print(f"  hardcoded-pass findings: {static_findings}")
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
