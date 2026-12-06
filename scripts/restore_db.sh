#!/usr/bin/env bash
# Restore the latest dump into a throwaway database and run db/verify.sql.
# Only --check is supported: this script never overwrites an existing database.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

MODE="${1:---check}"
if [ "$MODE" != "--check" ]; then
  echo "usage: $0 --check" >&2
  exit 2
fi

for tool in pg_restore psql createdb dropdb; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "$tool not found; install PostgreSQL client tools" >&2
    exit 1
  fi
done

LATEST="$(ls -1t .backups/*.dump 2>/dev/null | head -n 1 || true)"
if [ -z "$LATEST" ]; then
  echo "no dump found in .backups/; run make backup first" >&2
  exit 1
fi

if [ -f "${LATEST}.sha256" ]; then
  EXPECTED="$(cat "${LATEST}.sha256")"
  ACTUAL="$(sha256sum "$LATEST" | awk '{print $1}')"
  if [ "$EXPECTED" != "$ACTUAL" ]; then
    echo "checksum mismatch for $LATEST" >&2
    exit 1
  fi
  echo "checksum: ok"
fi

TARGET="langlab_restore_check_$$"
cleanup() { dropdb --if-exists "$TARGET" >/dev/null 2>&1 || true; }
trap cleanup EXIT

createdb "$TARGET"
pg_restore --dbname="$TARGET" --no-owner --no-privileges "$LATEST"
psql "postgresql:///$TARGET" -v ON_ERROR_STOP=1 -f db/verify.sql > /tmp/langlab-restore-verify.log
if ! grep -q "ALL CHECKS PASSED" /tmp/langlab-restore-verify.log; then
  echo "restore verification failed; see /tmp/langlab-restore-verify.log" >&2
  exit 1
fi

echo "restore check: ok ($LATEST -> $TARGET)"
