#!/usr/bin/env python3
"""Scan the repository for secret-like content and sensitive file names.

Used by pre-commit (``--staged``) and by ``scripts/healthcheck.py``. Findings
are printed by location only; the matched value itself is never echoed.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SKIP_DIRS = {
    ".git",
    ".backups",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    "node_modules",
    "artifacts",
    "data",
}
TEXT_SUFFIXES = {
    "",
    ".py",
    ".md",
    ".yml",
    ".yaml",
    ".json",
    ".toml",
    ".ini",
    ".cfg",
    ".txt",
    ".html",
    ".js",
    ".css",
    ".sql",
    ".sh",
    ".mako",
    ".example",
    ".env",
    ".xml",
}
MAX_BYTES = 2_000_000

SENSITIVE_NAMES = [
    re.compile(r"^cookies?\d*\.txt$", re.IGNORECASE),
    re.compile(r".*_url\.txt$", re.IGNORECASE),
    re.compile(r"^playurl.*\.json$", re.IGNORECASE),
    re.compile(r"^view\.json$", re.IGNORECASE),
    re.compile(r"\.pem$|\.key$|\.p12$|\.pfx$", re.IGNORECASE),
    re.compile(r"^id_(rsa|ed25519)$", re.IGNORECASE),
    re.compile(r"^credentials.*\.json$", re.IGNORECASE),
    re.compile(r"^service-account.*\.json$", re.IGNORECASE),
]

CONTENT_PATTERNS = [
    ("private-key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("aws-access-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
    ("slack-token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{20,}\b")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("stripe-secret", re.compile(r"\bsk_live_[0-9A-Za-z]{20,}\b")),
    ("bilibili-cookie", re.compile(r"\b(?:SESSDATA|bili_jct|DedeUserID)=[A-Za-z0-9%._-]{10,}")),
    (
        "signed-url",
        re.compile(r"https?://[^\s\"'<>]+[?&](?:signature|sign|auth_key)=[A-Za-z0-9%._-]{20,}"),
    ),
]
PLACEHOLDERS = ("example", "placeholder", "your-", "changeme", "redacted", "xxxx", "****", "<", "${")


def iter_files() -> list[Path]:
    files: list[Path] = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.relative_to(ROOT).parts):
            continue
        if path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        if path.stat().st_size > MAX_BYTES:
            continue
        files.append(path)
    return files


def staged_files() -> list[Path]:
    result = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "--diff-filter=ACM", "-z"],
        cwd=ROOT,
        capture_output=True,
    )
    if result.returncode != 0:
        return iter_files()
    names = [name for name in result.stdout.decode("utf-8", "ignore").split("\0") if name]
    return [ROOT / name for name in names if (ROOT / name).is_file()]


def scan(paths: list[Path]) -> list[dict]:
    findings: list[dict] = []
    for path in paths:
        relative = str(path.relative_to(ROOT))
        if path.name != ".env.example" and any(pattern.search(path.name) for pattern in SENSITIVE_NAMES):
            findings.append({"path": relative, "line": 0, "kind": "sensitive-filename", "match": path.name})
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            lowered = line.lower()
            for kind, pattern in CONTENT_PATTERNS:
                if not pattern.search(line):
                    continue
                if any(token in lowered for token in PLACEHOLDERS):
                    continue
                findings.append({"path": relative, "line": number, "kind": kind, "match": "<redacted>"})
    return findings


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--staged", action="store_true", help="scan only staged files")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    args = parser.parse_args()

    paths = staged_files() if args.staged else iter_files()
    findings = scan(paths)
    if args.json:
        print(json.dumps({"scanned": len(paths), "findings": findings}, indent=2))
    else:
        print(f"scanned {len(paths)} file(s); findings: {len(findings)}")
        for finding in findings:
            print(f"  {finding['kind']}: {finding['path']}:{finding['line']}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
