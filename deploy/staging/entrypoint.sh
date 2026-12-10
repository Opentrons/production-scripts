#!/usr/bin/env bash
# Staging entrypoint: copy the repo to the production layout, put nginx in front
# with the production /ai-abr/ block, then run the real deploy/ai-abr.sh without systemd.
set -euo pipefail

SOURCE_ROOT="${STAGING_SOURCE:-/src}"
REMOTE_ROOT="${STAGING_REMOTE_ROOT:-/opt/production-platform}"
HTTP_PORT="${STAGING_HTTP_PORT:-8080}"
export AI_ABR_PORT="${AI_ABR_PORT:-8765}"

if [ ! -f "$SOURCE_ROOT/apps/ai-abr/web/dist/index.html" ]; then
    echo "AI-ABR frontend is not built. Run 'make staging-up' (it builds with VITE_BASE_PATH=/ai-abr/)."
    exit 1
fi
if ! grep -q '/ai-abr/' "$SOURCE_ROOT/apps/ai-abr/web/dist/index.html"; then
    echo "web/dist was not built with base path /ai-abr/. Run 'make staging-up' to rebuild it."
    exit 1
fi

# The source tree is mounted read-only, and ai-abr.sh writes into it (.venv, sandbox/, .env).
# Mirror what deploy/remote-ai-abr.sh rsyncs. Excluded paths are kept (no --delete-excluded),
# so the .venv volume and runtime state survive restarts.
mkdir -p "$REMOTE_ROOT/apps/ai-abr" "$REMOTE_ROOT/deploy"
rsync -a --delete \
    --exclude '.venv/' --exclude '.node/' --exclude 'node_modules/' --exclude '__pycache__/' \
    --exclude '.pytest_cache/' --exclude 'abr_videos/' \
    --exclude '/sandbox/logs/' --exclude '/sandbox/summaries/' --exclude '/sandbox/workspaces/' \
    --exclude '/sandbox/.agents/' --exclude '/sandbox/.tmp*/' --exclude '/sandbox/bin/' \
    --exclude '/sandbox/Library/' --exclude '/sandbox/.opentrons/' \
    "$SOURCE_ROOT/apps/ai-abr/" "$REMOTE_ROOT/apps/ai-abr/"
rsync -a --delete --exclude '/staging/' "$SOURCE_ROOT/deploy/" "$REMOTE_ROOT/deploy/"

# ssh refuses keys with bad ownership or modes, which a bind mount from macOS has.
if [ -d /root/.ssh-host ] && [ -n "$(ls -A /root/.ssh-host 2>/dev/null | grep -v '^.gitkeep$' || true)" ]; then
    rm -rf /root/.ssh
    cp -a /root/.ssh-host /root/.ssh
    chown -R root:root /root/.ssh
    chmod 700 /root/.ssh
    find /root/.ssh -type f -exec chmod 600 {} +
    echo "Copied SSH config from STAGING_SSH_DIR for robot access."
fi

# Same nginx pieces production's deploy/web.sh uses.
source "$REMOTE_ROOT/deploy/lib/ai-abr-nginx.sh"
{
    write_upgrade_map
    cat <<EOF

server {
    listen $HTTP_PORT;
    server_name _;
    absolute_redirect off;
    client_max_body_size 200m;

EOF
    write_ai_abr_locations
    cat <<'EOF'
    location / {
        return 404;
    }
}
EOF
} > /etc/nginx/conf.d/staging.conf
nginx -t
nginx

cd "$REMOTE_ROOT"
echo "Staging: http://localhost:$HTTP_PORT/ai-abr/"
exec bash deploy/ai-abr.sh
