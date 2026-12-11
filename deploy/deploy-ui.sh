#!/usr/bin/env bash
# Publish the static AllSpeak UI to the DreamHost subdomain.
#
#   DREAMHOST_USER=me DREAMHOST_HOST=example.com \
#   DREAMHOST_PATH=/home/me/hotm.eclecity.net ./deploy/deploy-ui.sh
#
# The production API address is copied from ui/config.production.json. Pass
# "local" to leave the checked-in localhost config in place instead.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MODE="${1:-production}"

if [ -f "$ROOT/deploy/deploy-ui.conf" ]; then
    # shellcheck disable=SC1091
    . "$ROOT/deploy/deploy-ui.conf"
fi

: "${DREAMHOST_USER:?Set DREAMHOST_USER}"
: "${DREAMHOST_HOST:?Set DREAMHOST_HOST}"
: "${DREAMHOST_PATH:?Set DREAMHOST_PATH to the web directory for the subdomain}"

if [ -z "$DREAMHOST_PATH" ] || [ "$DREAMHOST_PATH" = "/" ]; then
    echo "Refusing to deploy to '$DREAMHOST_PATH'" >&2
    exit 2
fi
case "$DREAMHOST_PATH" in
    /*) ;;
    *) echo "DREAMHOST_PATH must be absolute" >&2; exit 2 ;;
esac

case "$MODE" in
    production) CONFIG="$ROOT/ui/config.production.json" ;;
    local)      CONFIG="$ROOT/ui/config.json" ;;
    *) echo "Usage: $0 [production|local]" >&2; exit 2 ;;
esac

RSYNC=(rsync -av --delete --chmod=D755,F644
    --exclude '.DS_Store'
    --exclude '.dh-diag'
    --exclude '*.kate-swp'
    --exclude 'splash-old.jpg'
    --exclude 'config.production.json')

if [ -n "${DRY_RUN:-}" ]; then
    RSYNC+=(--dry-run)
fi

"${RSYNC[@]}" "$ROOT/ui/" "$DREAMHOST_USER@$DREAMHOST_HOST:$DREAMHOST_PATH/"

if [ -n "${DRY_RUN:-}" ]; then
    echo "Would copy $CONFIG to $DREAMHOST_PATH/config.json"
    exit 0
fi

scp "$CONFIG" "$DREAMHOST_USER@$DREAMHOST_HOST:$DREAMHOST_PATH/config.json"

echo
echo "UI deployed. Open https://hotm.eclecity.net/"
