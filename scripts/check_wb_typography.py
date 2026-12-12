#!/usr/bin/env python3
"""Fail when the workbench canvas hard-codes font sizes instead of role tokens."""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = ROOT / "web" / "src" / "features" / "workbench" / "workbench.css"
SCOPED = re.compile(r"\.wb-(canvas|node|lod|path-rail|zoom|round-small|world|edge)")
RULE = re.compile(r"([^{}]+)\{([^{}]*)\}", re.S)
FONT_SIZE = re.compile(r"font-size\s*:\s*([^;]+);")
ROLE_VAR = re.compile(r"var\(\s*(--wb-fs-[a-z-]+)\s*\)")
REQUIRED = {
    "--wb-fs-meta",
    "--wb-fs-node-lg",
    "--wb-fs-node",
    "--wb-fs-node-sm",
    "--wb-fs-body",
    "--wb-fs-badge",
}


def main() -> int:
    text = CSS.read_text(encoding="utf-8")
    defined = set(re.findall(r"(--wb-fs-[a-z-]+)\s*:", text))
    missing = sorted(REQUIRED - defined)
    errors: list[str] = []
    if missing:
        errors.append(f"missing role variables: {', '.join(missing)}")

    scoped_rules = 0
    font_sizes = 0
    used: set[str] = set()
    for selector, body in RULE.findall(text):
        selector = " ".join(selector.split())
        if not SCOPED.search(selector):
            continue
        scoped_rules += 1
        for raw in FONT_SIZE.findall(body):
            font_sizes += 1
            value = raw.strip()
            names = ROLE_VAR.findall(value)
            used.update(names)
            if not names or "px" in value:
                line = text[: text.find(body)].count("\n") + 1
                errors.append(f"{selector} uses font-size: {value} (line ~{line})")

    unknown = sorted(used - defined)
    for name in unknown:
        errors.append(f"undefined role variable used: {name}")

    if errors:
        print("workbench typography check failed:", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 1

    print(
        f"workbench typography ok: {scoped_rules} scoped rules, "
        f"{font_sizes} font-size declarations, {len(used)} role variables"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
