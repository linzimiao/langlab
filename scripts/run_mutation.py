#!/usr/bin/env python3
"""Run mutation testing for core modules and write evidence.

Scope and test selection come from [tool.mutmut] in pyproject.toml. The report
includes hashes of sources, selected tests and pyproject.toml so healthcheck can
detect stale evidence after code changes.

``--if-stale`` skips the run when the existing report was produced from the
same inputs. Mutation score = killed / (killed + survived); timeouts are
reported separately and excluded from the denominator.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
import tomllib
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "health" / "mutation.json"
STATS = ROOT / "mutants" / "mutmut-cicd-stats.json"
THRESHOLD = 60.0
TARGET = 75.0
PYTHON = sys.executable
SURVIVOR_LINE = re.compile(r"^\s*(\S+):\s+survived\s*$")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def config() -> dict:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return data.get("tool", {}).get("mutmut", {})


def inputs() -> dict[str, str]:
    cfg = config()
    paths = list(cfg.get("source_paths", [])) + list(cfg.get("pytest_add_cli_args_test_selection", []))
    paths.append("pyproject.toml")
    return {str(path): sha256(ROOT / path) for path in paths if (ROOT / path).is_file()}


def run(cmd: list[str], timeout: int) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=timeout)


def survivors() -> list[str]:
    proc = run([PYTHON, "-m", "mutmut", "results"], timeout=120)
    found = []
    for line in (proc.stdout or "").splitlines():
        match = SURVIVOR_LINE.match(line)
        if match:
            found.append(match.group(1))
    return found


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--if-stale", action="store_true", help="skip when inputs match the existing report")
    parser.add_argument("--timeout", type=int, default=3600)
    args = parser.parse_args()

    current_inputs = inputs()
    if args.if_stale and OUT.is_file():
        try:
            previous = json.loads(OUT.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            previous = {}
        if previous.get("inputs") == current_inputs and previous.get("score") is not None:
            print(f"mutation: fresh report for current inputs (score {previous['score']}%), skipping")
            return 0

    started = time.perf_counter()
    result: dict = {
        "schema": "langlab-mutation/v1",
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "threshold": THRESHOLD,
        "target": TARGET,
        "inputs": current_inputs,
        "command": "python -m mutmut run && python -m mutmut export-cicd-stats",
    }
    try:
        proc = run([PYTHON, "-m", "mutmut", "run"], timeout=args.timeout)
        export = run([PYTHON, "-m", "mutmut", "export-cicd-stats"], timeout=120)
        if not STATS.is_file():
            raise RuntimeError(f"mutmut stats missing; run exit {proc.returncode}; export exit {export.returncode}")
        stats = json.loads(STATS.read_text(encoding="utf-8"))
        killed = int(stats.get("killed", 0))
        survived = int(stats.get("survived", 0))
        denominator = killed + survived
        score = round(100 * killed / denominator, 1) if denominator else 0.0
        result.update(
            {
                "stats": stats,
                "score": score,
                "killed": killed,
                "survived": survived,
                "timeout": int(stats.get("timeout", 0)),
                "survivors_sample": survivors()[:20],
                "status": "pass" if denominator and score >= THRESHOLD else "fail",
                "run_exit_code": proc.returncode,
                "run_output_tail": (proc.stdout or proc.stderr).strip().splitlines()[-8:],
                "duration_seconds": round(time.perf_counter() - started, 1),
            }
        )
    except Exception as exc:
        result.update(
            {
                "status": "fail",
                "score": 0.0,
                "error": f"{type(exc).__name__}: {str(exc)[:400]}",
                "duration_seconds": round(time.perf_counter() - started, 1),
            }
        )

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"mutation: {result['status']} · score={result.get('score')}% "
        f"({result.get('killed', '—')} killed / {result.get('survived', '—')} survived) "
        f"threshold={THRESHOLD}% · {result.get('duration_seconds', '—')}s"
    )
    if result.get("survivors_sample"):
        print("survivors sample: " + ", ".join(result["survivors_sample"][:5]))
    return 0 if result["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
