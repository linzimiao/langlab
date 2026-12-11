#!/usr/bin/env bash
# Provision an Ubuntu 24.04 host for LangLab (run once as root).
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/langlab}"
APP_USER="${APP_USER:-langlab}"
ENV_DIR="${ENV_DIR:-/etc/langlab}"
NODE_MAJOR="${NODE_MAJOR:-22}"

if [[ "${EUID}" -ne 0 ]]; then
  echo "bootstrap.sh must run as root" >&2
  exit 1
fi

# shellcheck disable=SC1091
. /etc/os-release
if [[ "${ID:-}" != "ubuntu" || "${VERSION_ID:-}" != "24.04" ]]; then
  echo "Expected Ubuntu 24.04, found ${PRETTY_NAME:-unknown}" >&2
  exit 1
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends \
  build-essential ca-certificates curl git libpq-dev rsync \
  nginx certbot python3-certbot-nginx ufw \
  postgresql-16 postgresql-16-pgvector postgresql-contrib \
  python3.12 python3.12-dev python3.12-venv

if ! command -v node >/dev/null 2>&1 ||
  [[ "$(node -p 'process.versions.node.split(".")[0]')" -lt "${NODE_MAJOR}" ]]; then
  curl -fsSL "https://deb.nodesource.com/setup_${NODE_MAJOR}.x" | bash -
  apt-get install -y nodejs
fi

systemctl enable --now postgresql
systemctl enable --now nginx

if ! id "${APP_USER}" >/dev/null 2>&1; then
  useradd --system --home-dir "${APP_DIR}" --no-create-home --shell /usr/sbin/nologin "${APP_USER}"
fi
# Keep APP_DIR empty so `git clone <repo-url> /opt/langlab` works; runtime
# directories are created by deploy_app.sh.
install -d -o "${APP_USER}" -g "${APP_USER}" "${APP_DIR}"
install -d -m 0750 "${ENV_DIR}"

ufw allow OpenSSH
ufw allow 'Nginx Full'
ufw --force enable

echo "bootstrap complete"
echo "  app dir: ${APP_DIR} (user ${APP_USER})"
echo "  env dir: ${ENV_DIR}"
echo "  next: sync the repository, then deploy/init_db.sh and deploy/deploy_app.sh"
