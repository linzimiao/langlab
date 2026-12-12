#!/usr/bin/env python3
"""Static guard: the Workbench surface must never call expand_text."""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGETS = [
    ROOT / "api" / "workbench.py",
    ROOT / "scripts" / "seed_workbench.py",
    *sorted((ROOT / "web" / "src" / "features" / "workbench").glob("*.ts")),
    *sorted((ROOT / "web" / "src" / "features" / "workbench").glob("*.tsx")),
]

FORBIDDEN = re.compile(r"\bexpand_text\b")


def main() -> int:
    offenders = []
    for path in TARGETS:
        if not path.exists():
            continue
        for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if FORBIDDEN.search(line):
                offenders.append(f"{path.relative_to(ROOT)}:{line_no}: {line.strip()}")
    if offenders:
        print("workbench verbatim guard failed: expand_text is forbidden")
        for item in offenders:
            print(item)
        return 1
    print(f"workbench verbatim guard ok: {len(TARGETS)} files, no expand_text")
    return 0


if __name__ == "__main__":
    sys.exit(main())
