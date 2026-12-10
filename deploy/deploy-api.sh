#!/usr/bin/env bash
# Publish the FastAPI service to the Hetzner box and restart it.
#
#   HOTM_HOST=server.example.com ./deploy/deploy-api.sh
#
# Assumes the one-time setup in deploy/README.md: the hotm user, /srv/hotm/api,
# /srv/hotm/data, .env, the systemd unit and Caddy.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"

if [ -f "$ROOT/deploy/deploy-api.conf" ]; then
    # shellcheck disable=SC1091
    . "$ROOT/deploy/deploy-api.conf"
fi

: "${HOTM_HOST:?Set HOTM_HOST}"
HOTM_USER="${HOTM_USER:-hotm}"
HOTM_PATH="${HOTM_PATH:-/srv/hotm/api}"

if [ -z "$HOTM_PATH" ] || [ "$HOTM_PATH" = "/" ] || [ "$HOTM_PATH" = "/srv" ]; then
    echo "Refusing to deploy to '$HOTM_PATH'" >&2
    exit 2
fi
case "$HOTM_PATH" in
    /srv/*) ;;
    *) echo "HOTM_PATH must be under /srv" >&2; exit 2 ;;
esac

rsync -av --delete --chmod=D755,F644 \
    --exclude '.venv' \
    --exclude '__pycache__' \
    --exclude '.pytest_cache' \
    --exclude '*.pyc' \
    --exclude 'hotm.db' \
    --exclude '.env' \
    "$ROOT/api/" "$HOTM_USER@$HOTM_HOST:$HOTM_PATH/"

ssh "$HOTM_USER@$HOTM_HOST" "cd '$HOTM_PATH' \
    && if [ ! -d .venv ]; then python3 -m venv .venv; fi \
    && .venv/bin/pip install -q -r requirements.txt \
    && sudo chown -R hotm:hotm /srv/hotm \
    && sudo systemctl restart hotm-api \
    && systemctl --no-pager --lines=5 status hotm-api"

echo
echo "API deployed. Check https://hotm-api.eclecity.net/health"
