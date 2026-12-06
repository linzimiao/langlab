#!/usr/bin/env bash
# Create a custom-format PostgreSQL dump plus a sha256 sidecar in .backups/.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

DATABASE_URL="${DATABASE_URL:-postgresql:///langlab}"
DATABASE_URL="${DATABASE_URL/postgresql+psycopg:/postgresql:}"

if ! command -v pg_dump >/dev/null 2>&1; then
  echo "pg_dump not found; install PostgreSQL client tools" >&2
  exit 1
fi

mkdir -p .backups
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DUMP=".backups/langlab-${STAMP}.dump"

pg_dump "$DATABASE_URL" --format=custom --no-owner --no-privileges --file="$DUMP"
sha256sum "$DUMP" | awk '{print $1}' > "${DUMP}.sha256"

echo "backup: $DUMP"
echo "bytes: $(stat -c '%s' "$DUMP")"
echo "sha256: $(cat "${DUMP}.sha256")"
echo "restore check: ./scripts/restore_db.sh --check"
