#!/usr/bin/env bash
# Install or update LangLab on the target host. Run as root after syncing code.
# First deployment: RUN_SEED=1 deploy/deploy_app.sh
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/langlab}"
APP_USER="${APP_USER:-langlab}"
ENV_FILE="${ENV_FILE:-/etc/langlab/langlab.env}"
PYTHON="${PYTHON:-python3.12}"
RUN_SEED="${RUN_SEED:-0}"

if [[ "${EUID}" -ne 0 ]]; then
  echo "deploy_app.sh must run as root" >&2
  exit 1
fi
if [[ ! -f "${ENV_FILE}" ]]; then
  echo "missing ${ENV_FILE}" >&2
  exit 1
fi
if [[ ! -f "${APP_DIR}/requirements.txt" ]]; then
  echo "missing ${APP_DIR}/requirements.txt; sync the repository first" >&2
  exit 1
fi
if ! systemctl cat langlab-api.service >/dev/null 2>&1; then
  echo "install deploy/systemd/production/langlab-api.service before deploying" >&2
  exit 1
fi

# Keep the tree writable by the service user regardless of how it was synced.
chown -R "${APP_USER}:${APP_USER}" "${APP_DIR}"
install -d -o "${APP_USER}" -g "${APP_USER}" \
  "${APP_DIR}/logs" "${APP_DIR}/.backups" "${APP_DIR}/research_exports" "${APP_DIR}/data"
cd "${APP_DIR}"

set -a
# shellcheck disable=SC1090
. "${ENV_FILE}"
set +a

if [[ ! -x "${APP_DIR}/.venv/bin/python" ]]; then
  runuser -u "${APP_USER}" -- "${PYTHON}" -m venv "${APP_DIR}/.venv"
fi

runuser -u "${APP_USER}" -- "${APP_DIR}/.venv/bin/pip" install \
  --disable-pip-version-check -r "${APP_DIR}/requirements.txt"
runuser -u "${APP_USER}" -- env npm_config_cache="${APP_DIR}/.npm" \
  npm --prefix "${APP_DIR}/web" ci
runuser -u "${APP_USER}" -- npm --prefix "${APP_DIR}/web" run build
runuser -u "${APP_USER}" -- env DATABASE_URL="${DATABASE_URL}" \
  "${APP_DIR}/.venv/bin/alembic" -c "${APP_DIR}/alembic.ini" upgrade head

if [[ "${RUN_SEED}" == "1" ]]; then
  runuser -u "${APP_USER}" -- env PATH="${APP_DIR}/.venv/bin:${PATH}" \
    make -C "${APP_DIR}" seed
fi

systemctl restart langlab-api
for _ in $(seq 1 30); do
  if curl -fsS --max-time 3 "http://127.0.0.1:${API_PORT:-8000}/health" >/dev/null; then
    echo "api healthy on port ${API_PORT:-8000}"
    exit 0
  fi
  sleep 2
done
echo "api did not become healthy; see ${APP_DIR}/logs/api.log" >&2
exit 1
