#!/usr/bin/env bash
# Create the LangLab role, database and required extensions from DATABASE_URL.
# Run as root on the target host; PostgreSQL is reached through the postgres OS user.
set -euo pipefail

ENV_FILE="${ENV_FILE:-/etc/langlab/langlab.env}"

if [[ -z "${DATABASE_URL:-}" && -f "${ENV_FILE}" ]]; then
  DATABASE_URL="$(sed -n 's/^DATABASE_URL=//p' "${ENV_FILE}" | tail -n 1)"
fi
if [[ -z "${DATABASE_URL:-}" ]]; then
  echo "DATABASE_URL is not set (environment or ${ENV_FILE})" >&2
  exit 1
fi

IFS=$'\t' read -r DB_USER DB_PASSWORD DB_NAME < <(
  python3 - "${DATABASE_URL}" <<'PY'
import sys
import urllib.parse

raw = sys.argv[1].replace("postgresql+psycopg://", "postgresql://", 1)
url = urllib.parse.urlparse(raw)
print(
    "\t".join(
        [
            urllib.parse.unquote(url.username or ""),
            urllib.parse.unquote(url.password or ""),
            (url.path or "/langlab").lstrip("/"),
        ]
    )
)
PY
)

[[ "${DB_USER}" =~ ^[A-Za-z0-9_]+$ ]] || {
  echo "invalid database role name: ${DB_USER}" >&2
  exit 1
}
[[ "${DB_NAME}" =~ ^[A-Za-z0-9_]+$ ]] || {
  echo "invalid database name: ${DB_NAME}" >&2
  exit 1
}
if [[ -z "${DB_PASSWORD}" ]]; then
  echo "DATABASE_URL must include a password" >&2
  exit 1
fi

role_exists="$(runuser -u postgres -- psql -tAc "SELECT 1 FROM pg_roles WHERE rolname = '${DB_USER}'")"
if [[ "${role_exists}" != "1" ]]; then
  runuser -u postgres -- psql -v ON_ERROR_STOP=1 -v role="${DB_USER}" -v pw="${DB_PASSWORD}" <<'SQL'
CREATE ROLE :"role" LOGIN PASSWORD :'pw';
SQL
else
  runuser -u postgres -- psql -v ON_ERROR_STOP=1 -v role="${DB_USER}" -v pw="${DB_PASSWORD}" <<'SQL'
ALTER ROLE :"role" WITH PASSWORD :'pw';
SQL
fi

db_exists="$(runuser -u postgres -- psql -tAc "SELECT 1 FROM pg_database WHERE datname = '${DB_NAME}'")"
if [[ "${db_exists}" != "1" ]]; then
  runuser -u postgres -- createdb -O "${DB_USER}" "${DB_NAME}"
fi

runuser -u postgres -- psql -d "${DB_NAME}" -v ON_ERROR_STOP=1 <<'SQL'
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS citext;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS unaccent;
CREATE EXTENSION IF NOT EXISTS vector;
SQL

echo "database ready: ${DB_NAME} (owner ${DB_USER})"
