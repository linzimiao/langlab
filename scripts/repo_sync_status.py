#!/usr/bin/env python3
"""Repository status with optional strict assertions.

Usage:
    python3 scripts/repo_sync_status.py            # report only, always exit 0 if git works
    python3 scripts/repo_sync_status.py --strict   # assert; exit 1 on hard failures
    python3 scripts/repo_sync_status.py --strict --fetch  # fetch first, then assert

No writes. Network access only with ``--fetch``.

Strict mode fails (exit 1) when any of these hold:

* ``remote.origin.fetch`` does not track all branches
  (``+refs/heads/*:refs/remotes/origin/*``) -- a narrow refspec hides branches
  silently, which has already caused wrong conclusions on three hosts.
* HEAD is behind ``origin/master`` (run with ``--fetch`` to refresh first).
* ``STATUS.md`` is missing, or its recorded master sha cannot be parsed, or that
  sha is not an ancestor of HEAD (i.e. it points at a commit that is not on
  this history).

Status-only warning (printed, still exit 0): ``STATUS.md`` records an older
ancestor than HEAD. That is normal between a commit and the STATUS refresh; the
CI ``state-consistency`` job is the place to require same-PR updates.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FULL_REFSPEC = "+refs/heads/*:refs/remotes/origin/*"
STATUS_PATH = ROOT / "STATUS.md"


def git(*args: str) -> tuple[int, str]:
    proc = subprocess.run(
        ["git", *args],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    return proc.returncode, (proc.stdout if proc.returncode == 0 else proc.stderr).strip()


def read_status_sha() -> tuple[str | None, str]:
    """Return (sha, reason). sha is None when it cannot be read."""
    if not STATUS_PATH.exists():
        return None, "STATUS.md missing"
    text = STATUS_PATH.read_text(encoding="utf-8")
    match = re.search(r"默认分支[^|]*\|[^|]*\|\s*`([0-9a-f]{7,40})`", text)
    if not match:
        return None, "cannot parse master sha from STATUS.md default-branch row"
    return match.group(1), ""


def main(argv: list[str]) -> int:
    strict = "--strict" in argv
    do_fetch = "--fetch" in argv
    failures: list[str] = []
    warnings: list[str] = []

    if do_fetch:
        code, out = git("fetch", "--all", "--prune")
        print(f"fetch: {'ok' if code == 0 else out}")

    code, branch = git("rev-parse", "--abbrev-ref", "HEAD")
    if code != 0:
        print(f"git error: {branch}", file=sys.stderr)
        return 2

    _, head = git("rev-parse", "HEAD")
    _, short = git("rev-parse", "--short", "HEAD")
    print(f"branch: {branch}")
    print(f"head: {short} {head}")

    code, refspec = git("config", "--get-all", "remote.origin.fetch")
    refspecs = [line for line in refspec.splitlines() if line.strip()]
    if FULL_REFSPEC in refspecs:
        print(f"refspec: full ({len(refspecs)} rule(s))")
    else:
        print(f"refspec: NARROW -> {refspecs}")
        if strict:
            failures.append(
                f"remote.origin.fetch does not track all branches; expected {FULL_REFSPEC}"
            )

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
            if strict and int(behind) > 0:
                failures.append(
                    f"HEAD is {behind} commit(s) behind origin/master; merge or rebase before asserting"
                )

    status_sha, reason = read_status_sha()
    if status_sha is None:
        print(f"status.md: unreadable ({reason})")
        if strict:
            failures.append(f"STATUS.md is unusable: {reason}")
    else:
        code, _ = git("merge-base", "--is-ancestor", status_sha, "HEAD")
        is_ancestor = code == 0
        same = status_sha == head or head.startswith(status_sha)
        print(f"status.md: records {status_sha} (head {short}, {'current' if same else 'ancestor' if is_ancestor else 'NOT on this history'})")
        if not same and is_ancestor:
            warnings.append(
                f"STATUS.md records ancestor {status_sha} but HEAD is {short}; refresh STATUS before merging"
            )
        if strict and not (same or is_ancestor):
            failures.append(
                f"STATUS.md records {status_sha}, which is not on HEAD's history"
            )

    for item in warnings:
        print(f"WARN: {item}")
    for item in failures:
        print(f"FAIL: {item}", file=sys.stderr)

    if failures:
        print(f"strict: FAILED ({len(failures)})", file=sys.stderr)
        return 1
    if strict:
        print("strict: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
