#!/usr/bin/env bash
# Pull the latest site + backend from git and restart services.
# Usage on the server: sudo bash /var/www/agiletechexpert/deploy/deploy.sh
set -euo pipefail

SITE_DIR="/var/www/agiletechexpert"
BRANCH="main"

cd "$SITE_DIR"
git fetch --all --prune
git reset --hard "origin/$BRANCH"
chown -R www-data:www-data "$SITE_DIR/public"
chown -R www-data:www-data "$SITE_DIR/backend"

# ffmpeg checks and cleans the careers video uploads (installed once)
if ! command -v ffprobe >/dev/null 2>&1; then
    DEBIAN_FRONTEND=noninteractive apt-get install -y -q ffmpeg >/dev/null 2>&1 \
        || { apt-get update -q >/dev/null 2>&1 && DEBIAN_FRONTEND=noninteractive apt-get install -y -q ffmpeg >/dev/null 2>&1; } \
        || echo "warning: ffmpeg could not be installed; videos are accepted after the basic file check only"
fi

# Backend deps (only if the venv exists; first-time setup is in docs/BACKEND.md)
if [ -x "$SITE_DIR/backend/venv/bin/pip" ]; then
    "$SITE_DIR/backend/venv/bin/pip" install -q -r "$SITE_DIR/backend/requirements.txt" || true
    systemctl restart agile-api || true
fi

# nginx: upload size for careers/HR files, camera for the careers video (idempotent, reverts itself on error)
python3 "$SITE_DIR/deploy/nginx_update.py" || true
nginx -t
systemctl reload nginx
echo "Deployed commit: $(git rev-parse --short HEAD)"

# Tell search engines (IndexNow: Bing and others) that pages changed
python3 "$SITE_DIR/deploy/indexnow.py" || true
