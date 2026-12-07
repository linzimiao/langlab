#!/usr/bin/env python3
"""Reconcile new listening events with their unified envelope copies.

Only events written by the 2B dual-write path (``envelope_version = 1``) are
checked; the 2782 historical events stay module-only by design.  Exits non-zero
when any missing, mismatched or core-only row is found so CI and health checks
can gate on it.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from sqlalchemy import create_engine

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api.platform.research_envelope import reconcile_listening  # noqa: E402
from api.settings import normalize_database_url  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--database-url",
        default=os.environ.get("DATABASE_URL", "postgresql:///langlab"),
        help="PostgreSQL DSN (defaults to $DATABASE_URL or postgresql:///langlab)",
    )
    parser.add_argument("--sample-limit", type=int, default=20)
    args = parser.parse_args()

    engine = create_engine(normalize_database_url(args.database_url), future=True)
    try:
        with engine.connect() as conn:
            result = reconcile_listening(conn, sample_limit=args.sample_limit)
    finally:
        engine.dispose()

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
