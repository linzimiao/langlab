#!/usr/bin/env python3
"""Read-only repository status: branch, HEAD, upstream, ahead/behind, dirty files.

Usage:
    python3 scripts/repo_sync_status.py

No network access, no writes. Exit code is 0 unless git itself cannot be run.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def git(*args: str) -> tuple[int, str]:
    proc = subprocess.run(
        ["git", *args],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    return proc.returncode, (proc.stdout if proc.returncode == 0 else proc.stderr).strip()


def main() -> int:
    code, branch = git("rev-parse", "--abbrev-ref", "HEAD")
    if code != 0:
        print(f"git error: {branch}", file=sys.stderr)
        return 2

    _, head = git("rev-parse", "HEAD")
    _, short = git("rev-parse", "--short", "HEAD")
    print(f"branch: {branch}")
    print(f"head: {short} {head}")

    code, upstream = git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}")
    if code == 0 and upstream:
        print(f"upstream: {upstream}")
        code, counts = git("rev-list", "--left-right", "--count", "@{upstream}...HEAD")
        if code == 0 and counts:
            behind, ahead = counts.split()
            print(f"ahead/behind: +{ahead} / -{behind}")
        else:
            print("ahead/behind: unknown")
    else:
        print("upstream: <none>")

    _, porcelain = git("status", "--porcelain=v1")
    dirty = [line for line in porcelain.splitlines() if line.strip()]
    print(f"dirty: {len(dirty)}")
    for line in dirty[:20]:
        print(f"  {line}")
    if len(dirty) > 20:
        print(f"  ... {len(dirty) - 20} more")

    _, master = git("rev-parse", "--short", "origin/master")
    if master:
        code, counts = git("rev-list", "--left-right", "--count", "origin/master...HEAD")
        if code == 0 and counts:
            behind, ahead = counts.split()
            print(f"origin/master: {master} (ahead +{ahead} / behind -{behind})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
