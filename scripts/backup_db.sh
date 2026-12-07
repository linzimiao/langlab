#!/usr/bin/env bash
# Create a custom-format PostgreSQL dump plus a sha256 sidecar in .backups/.
# Keeps BACKUP_RETENTION_DAYS (default 7) days of dumps.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

DATABASE_URL="${DATABASE_URL:-postgresql:///langlab}"
DATABASE_URL="${DATABASE_URL/postgresql+psycopg:/postgresql:}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-7}"

case "$RETENTION_DAYS" in
  ''|*[!0-9]*)
    echo "BACKUP_RETENTION_DAYS must be a non-negative integer" >&2
    exit 2
    ;;
esac

if ! command -v pg_dump >/dev/null 2>&1; then
  echo "pg_dump not found; install PostgreSQL client tools" >&2
  exit 1
fi

mkdir -p .backups
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DUMP=".backups/langlab-${STAMP}.dump"

pg_dump "$DATABASE_URL" --format=custom --no-owner --no-privileges --file="$DUMP"
sha256sum "$DUMP" | awk '{print $1}' > "${DUMP}.sha256"

if [ "$RETENTION_DAYS" -gt 0 ]; then
  find .backups -maxdepth 1 -type f \
    \( -name 'langlab-*.dump' -o -name 'langlab-*.dump.sha256' \) \
    -mtime +"$RETENTION_DAYS" -print -delete
fi

echo "backup: $DUMP"
echo "bytes: $(stat -c '%s' "$DUMP")"
echo "sha256: $(cat "${DUMP}.sha256")"
echo "retention: ${RETENTION_DAYS} days"
echo "restore check: ./scripts/restore_db.sh --check"
