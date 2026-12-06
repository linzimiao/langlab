#!/usr/bin/env python3
"""Inventory licenses for direct runtime/dev dependencies.

Reads requirements.txt and requirements-dev.txt, resolves installed metadata via
importlib.metadata, and writes docs/health/license-inventory.json.

This is evidence, not a legal conclusion: licenses are read from package
metadata, which can be incomplete or wrong. Unknown licenses are reported as
``unknown`` and never silently treated as permissive.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "docs" / "health" / "license-inventory.json"

REQ_FILES = {
    "runtime": ROOT / "requirements.txt",
    "dev": ROOT / "requirements-dev.txt",
}

PERMISSIVE = ("MIT", "BSD", "APACHE", "ISC", "PSF", "PYTHON SOFTWARE FOUNDATION", "UNLICENSE", "CC0")
WEAK_COPYLEFT = ("MPL", "EPL", "CDDL", "LGPL")
STRONG_COPYLEFT = ("AGPL", "GPL")
REQ_LINE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*(?:[<>=!~;].*)?$")


def normalize_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def parse_requirements(path: Path) -> list[str]:
    if not path.is_file():
        return []
    names = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        match = REQ_LINE.match(line)
        if match:
            names.append(match.group(1))
    return names


def license_text(meta: metadata.PackageMetadata) -> tuple[str, str]:
    expression = meta.get("License-Expression")
    if expression:
        return expression.strip(), "License-Expression"
    raw = (meta.get("License") or "").strip()
    if raw and len(raw) <= 120:
        return raw, "License"
    classifiers = [value for key, value in meta.items() if key == "Classifier" and value.startswith("License ::")]
    if classifiers:
        cleaned = [value.split("::")[-1].strip() for value in classifiers]
        return "; ".join(cleaned), "Classifier"
    if raw:
        return raw[:120].replace("\n", " "), "License (truncated)"
    return "", "none"


def classify(license_value: str) -> str:
    upper = license_value.upper()
    if not upper:
        return "unknown"
    if any(token in upper for token in WEAK_COPYLEFT):
        return "weak-copyleft"
    if any(token in upper for token in STRONG_COPYLEFT):
        return "strong-copyleft"
    if any(token in upper for token in PERMISSIVE):
        return "permissive"
    return "other"


def collect() -> dict:
    requested: dict[str, set[str]] = {}
    for scope, path in REQ_FILES.items():
        for name in parse_requirements(path):
            requested.setdefault(normalize_name(name), set()).add(scope)

    packages = []
    for normalized, scopes in sorted(requested.items()):
        try:
            dist = metadata.distribution(normalized)
        except metadata.PackageNotFoundError:
            packages.append(
                {
                    "name": normalized,
                    "version": None,
                    "scope": sorted(scopes),
                    "license": "",
                    "license_source": "not-installed",
                    "class": "unknown",
                    "homepage": None,
                }
            )
            continue
        meta = dist.metadata
        value, source = license_text(meta)
        packages.append(
            {
                "name": meta.get("Name") or normalized,
                "version": dist.version,
                "scope": sorted(scopes),
                "license": value,
                "license_source": source,
                "class": classify(value),
                "homepage": meta.get("Home-page") or meta.get("Project-URL"),
            }
        )

    counts = Counter(package["class"] for package in packages)
    unknown = [package["name"] for package in packages if package["class"] == "unknown"]
    copyleft = [package["name"] for package in packages if "copyleft" in package["class"]]
    return {
        "schema": "langlab-license-inventory/v1",
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "source_files": [str(path.relative_to(ROOT)) for path in REQ_FILES.values() if path.is_file()],
        "direct_dependencies": len(packages),
        "counts": dict(sorted(counts.items())),
        "unknown": unknown,
        "copyleft": copyleft,
        "packages": packages,
        "disclaimer": "Metadata-derived inventory; not legal advice. Verify unknown/copyleft licenses before distribution.",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--strict", action="store_true", help="exit non-zero when unknown licenses exist")
    args = parser.parse_args()

    data = collect()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"license inventory: {data['direct_dependencies']} direct deps, "
        f"counts={data['counts']}, unknown={len(data['unknown'])}, copyleft={len(data['copyleft'])}"
    )
    if data["unknown"]:
        print("unknown: " + ", ".join(data["unknown"]))
    if data["copyleft"]:
        print("copyleft: " + ", ".join(data["copyleft"]))
    return 1 if args.strict and data["unknown"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
