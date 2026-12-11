#!/usr/bin/env bash
# Obtain a Let's Encrypt certificate and let certbot add the TLS server block.
# DNS for DOMAIN must already point at this host, and port 80 must be reachable.
set -euo pipefail

DOMAIN="${DOMAIN:-}"
EMAIL="${EMAIL:-}"

if [[ -z "${DOMAIN}" || -z "${EMAIL}" ]]; then
  echo "usage: DOMAIN=example.com EMAIL=ops@example.com $0" >&2
  exit 1
fi
if ! command -v certbot >/dev/null 2>&1; then
  echo "certbot is not installed; run deploy/bootstrap.sh first" >&2
  exit 1
fi
if ! getent hosts "${DOMAIN}" >/dev/null 2>&1; then
  echo "warning: ${DOMAIN} does not resolve from this host" >&2
fi

certbot --nginx -d "${DOMAIN}" \
  --non-interactive --agree-tos --redirect -m "${EMAIL}"
systemctl reload nginx
echo "certificate installed for ${DOMAIN}"
