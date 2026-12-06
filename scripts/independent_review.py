#!/usr/bin/env python3
"""Scripted independent review of the health snapshot and its evidence.

This is not an external audit: the script lives in the same repository and is
written by the same team. It still provides a second, independently coded
recomputation of key claims:

* Gate status vs gate checks
* Confidence arithmetic and caps
* mutation/performance/backup/check-the-checker math
* JUnit counts and required behavior suites
* sampled fixed findings and their verification references
* blind spots and production evidence shape
* dashboard embedded payload (optional) and absence of a single health score

Writes docs/health/independent-review.json. Exit non-zero on any mismatch.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SNAPSHOT = ROOT / "docs" / "health" / "health-snapshot.json"
DEFAULT_OUT = ROOT / "docs" / "health" / "independent-review.json"
DASHBOARD = ROOT / "docs" / "audit" / "project-audit.html"
FINDINGS = ROOT / "docs" / "audit" / "findings.json"
CHECK_ALIASES = {
    "check:ci": "structure",
    "check:compose": "structure",
    "check:precommit": "structure",
    "check:setup": "structure",
    "check:migrations": "database",
    "check:links": "docs",
}
REQUIRED_SUITES = {"test_properties": 5, "test_contract": 5, "test_fault_injection": 6}


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_junit(path: Path) -> dict:
    tree = ET.parse(path)
    root = tree.getroot()
    cases = list(root.iter("testcase"))
    suites: dict[str, dict] = {}
    for case in cases:
        classname = case.get("classname") or ""
        parts = classname.split(".")
        suite = next((part for part in reversed(parts) if part.startswith("test_")), parts[-1] if parts else "unknown")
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


def mutation_inputs() -> dict[str, str]:
    import tomllib

    cfg = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8")).get("tool", {}).get("mutmut", {})
    paths = list(cfg.get("source_paths", [])) + list(cfg.get("pytest_add_cli_args_test_selection", []))
    paths.append("pyproject.toml")
    return {str(path): sha256(ROOT / path) for path in paths if (ROOT / path).is_file()}


def add(checks: list[dict], check_id: str, ok: bool, detail: str) -> None:
    checks.append({"id": check_id, "status": "pass" if ok else "fail", "detail": detail})


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", type=Path, default=DEFAULT_SNAPSHOT)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--skip-dashboard", action="store_true")
    args = parser.parse_args()

    snapshot = load_json(args.snapshot)
    checks: list[dict] = []
    warnings: list[str] = []

    add(checks, "schema", snapshot.get("schema") == "langlab-health/v2", f"schema={snapshot.get('schema')}")
    add(
        checks,
        "no_single_score",
        not any(key in snapshot for key in ("score", "checks_score", "findings_score")),
        "snapshot must not expose a single health score",
    )

    gate_checks = [item for item in snapshot.get("checks", []) if item.get("gate")]
    gate_failed = [item["id"] for item in gate_checks if item.get("status") != "pass"]
    expected_gate = "PASS" if gate_checks and not gate_failed else "FAIL"
    add(
        checks,
        "gate_consistency",
        snapshot.get("gate", {}).get("status") == expected_gate,
        f"declared={snapshot.get('gate', {}).get('status')} recomputed={expected_gate} failed={gate_failed}",
    )

    confidence = snapshot.get("confidence", {})
    dimensions = confidence.get("dimensions", [])
    raw = round(sum(item.get("weight", 0) * item.get("score", 0) for item in dimensions), 1)
    caps = [item.get("cap", 100) for item in confidence.get("caps", [])] or [100]
    expected_confidence = 0 if expected_gate == "FAIL" else round(min(raw, min(caps)))
    add(
        checks,
        "confidence_math",
        confidence.get("raw") == raw and confidence.get("score") == expected_confidence,
        f"declared raw={confidence.get('raw')} score={confidence.get('score')}; recomputed raw={raw} cap={min(caps)} score={expected_confidence}",
    )
    add(
        checks,
        "confidence_caps",
        bool(confidence.get("caps")) and all(item.get("reason") for item in confidence.get("caps", [])),
        f"{len(confidence.get('caps', []))} caps with reasons",
    )

    findings = load_json(FINDINGS)["findings"]
    fixed = sorted((item for item in findings if item.get("status") == "fixed"), key=lambda item: item["id"])
    step = max(1, len(fixed) // 8)
    sample = fixed[::step][:8]
    check_status = {item["id"]: item.get("status") for item in snapshot.get("checks", [])}
    sample_issues = []
    for finding in sample:
        for reference in finding.get("verified_by") or []:
            if reference.startswith("check:"):
                check_id = reference.split(":", 1)[1]
                if reference in CHECK_ALIASES:
                    warnings.append(f"{finding['id']} uses legacy {reference} -> {CHECK_ALIASES[reference]}")
                    check_id = CHECK_ALIASES[reference]
                if check_status.get(check_id) != "pass":
                    sample_issues.append(f"{finding['id']} -> {reference} is not pass")
            elif not (ROOT / reference).exists():
                sample_issues.append(f"{finding['id']} -> missing {reference}")
    add(
        checks,
        "findings_sample",
        not sample_issues,
        f"sampled {len(sample)} fixed findings; issues={sample_issues[:5]}",
    )

    try:
        tests = parse_junit(ROOT / "docs" / "health" / "pytest.xml")
        declared_tests = snapshot.get("evidence", {}).get("tests", {})
        tests_ok = (
            declared_tests.get("total") == tests["total"]
            and declared_tests.get("failures") == tests["failures"]
            and declared_tests.get("errors") == tests["errors"]
        )
        missing_suites = [
            name
            for name, minimum in REQUIRED_SUITES.items()
            if tests["suites"].get(name, {}).get("total", 0) < minimum
            or tests["suites"].get(name, {}).get("failures", 0)
            or tests["suites"].get(name, {}).get("errors", 0)
        ]
        add(checks, "junit_math", tests_ok, f"declared={declared_tests.get('total')} recomputed={tests['total']}")
        add(checks, "required_suites", not missing_suites, f"missing/weak={missing_suites}")
    except Exception as exc:
        add(checks, "junit_math", False, f"{type(exc).__name__}: {exc}")

    try:
        mutation = load_json(ROOT / "docs" / "health" / "mutation.json")
        denominator = mutation.get("killed", 0) + mutation.get("survived", 0)
        score = round(100 * mutation.get("killed", 0) / denominator, 1) if denominator else 0
        stale = mutation.get("inputs") != mutation_inputs()
        declared = snapshot.get("evidence", {}).get("mutation", {})
        add(
            checks,
            "mutation_math",
            score == mutation.get("score") and declared.get("score") == score and not stale,
            f"score={score} declared={declared.get('score')} stale={stale}",
        )
    except Exception as exc:
        add(checks, "mutation_math", False, f"{type(exc).__name__}: {exc}")

    try:
        perf = load_json(ROOT / "docs" / "health" / "performance.json")
        perf_ok = perf.get("status") == "pass" and all(
            item.get("p95_pass") and item.get("status_pass") and item.get("throughput_pass")
            for item in perf.get("endpoints", [])
        )
        add(
            checks,
            "performance_math",
            perf_ok and snapshot.get("evidence", {}).get("performance", {}).get("status") == "pass",
            f"status={perf.get('status')} endpoints={len(perf.get('endpoints', []))}",
        )
    except Exception as exc:
        add(checks, "performance_math", False, f"{type(exc).__name__}: {exc}")

    try:
        backup = load_json(ROOT / "docs" / "health" / "backup-restore.json")
        backup_ok = (
            backup.get("status") == "pass"
            and backup.get("verify_sql_passed")
            and not backup.get("row_count_mismatches")
            and not backup.get("checksum_mismatches")
            and not backup.get("missing_tables")
        )
        add(
            checks,
            "backup_math",
            backup_ok and snapshot.get("evidence", {}).get("backup_restore", {}).get("status") == "pass",
            f"status={backup.get('status')} rows={backup.get('rows_total')} checksum_mismatch={len(backup.get('checksum_mismatches', []))}",
        )
    except Exception as exc:
        add(checks, "backup_math", False, f"{type(exc).__name__}: {exc}")

    try:
        checker = load_json(ROOT / "docs" / "health" / "check-the-checker.json")
        checker_ok = (
            checker.get("status") == "pass"
            and checker.get("baseline_passed")
            and checker.get("detected") == checker.get("injected")
            and not checker.get("hardcoded_pass_findings")
            and checker.get("healthcheck_sha256") == sha256(ROOT / "scripts" / "healthcheck.py")
        )
        add(
            checks,
            "checker_math",
            checker_ok,
            f"status={checker.get('status')} detected={checker.get('detected')}/{checker.get('injected')} sha_match={checker.get('healthcheck_sha256') == sha256(ROOT / 'scripts' / 'healthcheck.py')}",
        )
    except Exception as exc:
        add(checks, "checker_math", False, f"{type(exc).__name__}: {exc}")

    try:
        licenses = load_json(ROOT / "docs" / "health" / "license-inventory.json")
        declared_license = snapshot.get("evidence", {}).get("licenses", {})
        add(
            checks,
            "license_consistency",
            declared_license.get("unknown") == len(licenses.get("unknown", []))
            and declared_license.get("copyleft") == len(licenses.get("copyleft", [])),
            f"unknown={len(licenses.get('unknown', []))} copyleft={len(licenses.get('copyleft', []))}",
        )
    except Exception as exc:
        add(checks, "license_consistency", False, f"{type(exc).__name__}: {exc}")

    blind = snapshot.get("blind_spots", [])
    add(
        checks,
        "blind_spots",
        bool(blind) and all(item.get("id") and item.get("evidence_level") for item in blind),
        f"{len(blind)} blind spots",
    )
    production = snapshot.get("production_evidence", {})
    add(
        checks,
        "production_evidence",
        production.get("status") in {"NONE", "PARTIAL", "PRESENT"}
        and production.get("e4_count") == len([item for item in production.get("items", []) if item.get("level") == "E4"]),
        f"status={production.get('status')} e4={production.get('e4_count')}",
    )

    if not args.skip_dashboard and DASHBOARD.is_file():
        text = DASHBOARD.read_text(encoding="utf-8")
        match = re.search(r'<script type="application/json" id="payload">(.*?)</script>', text, re.S)
        if not match:
            add(checks, "dashboard_payload", False, "payload script missing")
        else:
            try:
                payload = json.loads(match.group(1))
                same = payload.get("snapshot") == snapshot
                add(checks, "dashboard_payload", same, f"embedded snapshot matches={same}")
            except json.JSONDecodeError as exc:
                add(checks, "dashboard_payload", False, f"payload invalid: {exc}")
        add(
            checks,
            "dashboard_no_single_score",
            "Quality Confidence" in text and "95/100" not in text and "健康分" not in text,
            "dashboard shows confidence, not a single health score",
        )
    elif not args.skip_dashboard:
        add(checks, "dashboard_payload", False, "dashboard missing")

    generated = snapshot.get("generated_at", "")
    try:
        stamp = datetime.fromisoformat(generated.replace("Z", "+00:00"))
        age_hours = (datetime.now(UTC) - stamp).total_seconds() / 3600
        add(checks, "freshness", age_hours <= 168, f"age={age_hours:.1f}h")
    except Exception:
        add(checks, "freshness", False, f"invalid generated_at={generated}")

    mismatches = [item for item in checks if item["status"] == "fail"]
    result = {
        "schema": "langlab-independent-review/v1",
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "independence": "scripted, same repository; not an external audit (E2, not E3)",
        "snapshot": str(args.snapshot.relative_to(ROOT)) if args.snapshot.is_relative_to(ROOT) else str(args.snapshot),
        "checks": checks,
        "warnings": warnings,
        "sample": {"findings": [item["id"] for item in sample]},
        "manual": {"completed": False, "reason": "human quarterly review not yet scheduled"},
        "mismatches": mismatches,
        "status": "pass" if not mismatches else "fail",
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"independent review: {result['status']} · {len(checks)} checks · {len(mismatches)} mismatch(es)")
    for item in checks:
        print(f"  [{'PASS' if item['status'] == 'pass' else 'FAIL':4}] {item['id']:24} {item['detail']}")
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
