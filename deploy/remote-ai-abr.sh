#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPOSITORY_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

REMOTE_HOST="${REMOTE_HOST:-192.168.6.55}"
REMOTE_USER="${REMOTE_USER:-root}"
REMOTE_PASSWORD="${REMOTE_PASSWORD:-}"
REMOTE_SSH_PORT="${REMOTE_SSH_PORT:-22}"
REMOTE_ROOT="${REMOTE_ROOT:-/opt/production-platform}"
REMOTE_UV_BIN="${REMOTE_UV_BIN:-/root/.local/bin/uv}"
API_PORT="${API_PORT:-18090}"
WEB_HTTP_PORT="${WEB_HTTP_PORT:-80}"
WEB_HTTPS_PORT="${WEB_HTTPS_PORT:-443}"
DATA_CENTER_HTTP_PORT="${DATA_CENTER_HTTP_PORT:-}"
DATA_CENTER_ALLOWED_CIDRS="${DATA_CENTER_ALLOWED_CIDRS:-}"
SERVER_NAME="${SERVER_NAME:-_}"
SSL_CERTIFICATE="${SSL_CERTIFICATE:-/etc/ssl/production-platform/production-platform.crt}"
SSL_CERTIFICATE_KEY="${SSL_CERTIFICATE_KEY:-/etc/ssl/production-platform/production-platform.key}"
AI_ABR_PORT="${AI_ABR_PORT:-8765}"
AI_ABR_BASE_PATH="${AI_ABR_BASE_PATH:-/ai-abr/}"

for command_name in ssh rsync mktemp; do
    if ! command -v "$command_name" >/dev/null 2>&1; then
        echo "Error: $command_name is required"
        exit 1
    fi
done
if [ -n "$REMOTE_PASSWORD" ] && ! command -v sshpass >/dev/null 2>&1; then
    echo "Error: sshpass is required when REMOTE_PASSWORD is set"
    exit 1
fi

if [[ ! "$REMOTE_SSH_PORT" =~ ^[0-9]+$ ]]; then
    echo "Error: REMOTE_SSH_PORT must be numeric"
    exit 1
fi
if [[ ! "$API_PORT" =~ ^[0-9]+$ ]] || (( API_PORT < 1 || API_PORT > 65535 )); then
    echo "Error: API_PORT must be a valid TCP port"
    exit 1
fi
if [[ ! "$AI_ABR_PORT" =~ ^[0-9]+$ ]] || (( AI_ABR_PORT < 1 || AI_ABR_PORT > 65535 )); then
    echo "Error: AI_ABR_PORT must be a valid TCP port"
    exit 1
fi
if [ -n "$DATA_CENTER_HTTP_PORT" ] && { [[ ! "$DATA_CENTER_HTTP_PORT" =~ ^[0-9]+$ ]] || (( DATA_CENTER_HTTP_PORT < 1 || DATA_CENTER_HTTP_PORT > 65535 )); }; then
    echo "Error: DATA_CENTER_HTTP_PORT must be a valid TCP port"
    exit 1
fi
if [[ ! "$REMOTE_ROOT" =~ ^/[A-Za-z0-9._/-]+$ ]]; then
    echo "Error: REMOTE_ROOT must be an absolute path without spaces"
    exit 1
fi
case "$REMOTE_ROOT" in
    /|*/../*|*/..|*//*)
        echo "Error: REMOTE_ROOT must identify a dedicated deployment directory"
        exit 1
        ;;
esac

if [ ! -f "$REPOSITORY_ROOT/apps/ai-abr/web/dist/index.html" ]; then
    echo "Error: AI-ABR frontend is not built. Run the ai-abr-web-build make target first."
    exit 1
fi
if ! grep -q "$AI_ABR_BASE_PATH" "$REPOSITORY_ROOT/apps/ai-abr/web/dist/index.html"; then
    echo "Error: AI-ABR build is missing base path $AI_ABR_BASE_PATH. Rebuild with VITE_BASE_PATH set."
    exit 1
fi
if [ ! -f "$REPOSITORY_ROOT/apps/web-ui/dist/index.html" ] && [ "${WEB_SKIP_BUILD:-true}" = "true" ]; then
    : # The remote web.sh check uses the server copy of web-ui/dist.
fi

REMOTE_TARGET="$REMOTE_USER@$REMOTE_HOST"
CONTROL_DIR="$(mktemp -d "${TMPDIR:-/tmp}/production-ai-abr-deploy.XXXXXX")"
CONTROL_PATH="$CONTROL_DIR/ssh"
SSH_OPTIONS=(
    -p "$REMOTE_SSH_PORT"
    -o ControlMaster=auto
    -o ControlPersist=60
    -o "ControlPath=$CONTROL_PATH"
    -o StrictHostKeyChecking=accept-new
)
SSH_COMMAND=(ssh)
if [ -n "$REMOTE_PASSWORD" ]; then
    export SSHPASS="$REMOTE_PASSWORD"
    SSH_COMMAND=(sshpass -e ssh)
    SSH_OPTIONS+=(-o PreferredAuthentications=password -o PubkeyAuthentication=no)
fi
RSYNC_SSH="${SSH_COMMAND[*]} -p $REMOTE_SSH_PORT -o ControlMaster=auto -o ControlPersist=60 -o ControlPath=$CONTROL_PATH -o StrictHostKeyChecking=accept-new"
if [ -n "$REMOTE_PASSWORD" ]; then
    RSYNC_SSH="$RSYNC_SSH -o PreferredAuthentications=password -o PubkeyAuthentication=no"
fi

cleanup() {
    "${SSH_COMMAND[@]}" -p "$REMOTE_SSH_PORT" -o "ControlPath=$CONTROL_PATH" -O exit "$REMOTE_TARGET" >/dev/null 2>&1 || true
    rmdir "$CONTROL_DIR" >/dev/null 2>&1 || true
}
trap cleanup EXIT

echo "Connecting to $REMOTE_TARGET..."
"${SSH_COMMAND[@]}" "${SSH_OPTIONS[@]}" "$REMOTE_TARGET" \
    "mkdir -p '$REMOTE_ROOT/apps/ai-abr' '$REMOTE_ROOT/apps/web-ui' '$REMOTE_ROOT/deploy'"

echo "Syncing AI-ABR application and production assets..."
rsync -az --delete \
    --exclude '.env' \
    --exclude '.env.*' \
    --exclude '.venv/' \
    --exclude '.node/' \
    --exclude 'node_modules/' \
    --exclude 'web/node_modules/' \
    --exclude '/sandbox/logs/' \
    --exclude '/sandbox/summaries/' \
    --exclude '/sandbox/workspaces/' \
    --exclude '/sandbox/.agents/' \
    --exclude '/sandbox/.agents-stale-*/' \
    --exclude '/sandbox/.tmp*/' \
    --exclude '/sandbox/.artifacts.lock' \
    --exclude '/sandbox/bin/' \
    --exclude '/sandbox/Library/' \
    --exclude '/sandbox/.opentrons/' \
    --exclude '/sandbox/protocol_intent.json' \
    --exclude '/sandbox/error.jpg' \
    --exclude '/sandbox/run_summary.md' \
    --exclude 'abr_videos/' \
    --exclude '__pycache__/' \
    --exclude '.pytest_cache/' \
    -e "$RSYNC_SSH" \
    "$REPOSITORY_ROOT/apps/ai-abr/" \
    "$REMOTE_TARGET:$REMOTE_ROOT/apps/ai-abr/"


if [ -f "$REPOSITORY_ROOT/apps/ai-abr/.env" ]; then
    echo "Updating remote AI-ABR .env..."
    rsync -az -e "$RSYNC_SSH" \
        "$REPOSITORY_ROOT/apps/ai-abr/.env" \
        "$REMOTE_TARGET:$REMOTE_ROOT/apps/ai-abr/.env"
    "${SSH_COMMAND[@]}" "${SSH_OPTIONS[@]}" "$REMOTE_TARGET" \
        "chmod 600 '$REMOTE_ROOT/apps/ai-abr/.env'"
else
    echo "No local apps/ai-abr/.env; leaving the remote file unchanged."
fi

echo "Syncing deployment files..."
rsync -az -e "$RSYNC_SSH" \
    "$REPOSITORY_ROOT/deploy/web.sh" \
    "$REPOSITORY_ROOT/deploy/ai-abr.sh" \
    "$REPOSITORY_ROOT/deploy/update_version.py" \
    "$REMOTE_TARGET:$REMOTE_ROOT/deploy/"
rsync -az -e "$RSYNC_SSH" \
    "$REPOSITORY_ROOT/deploy/lib/" \
    "$REMOTE_TARGET:$REMOTE_ROOT/deploy/lib/"
rsync -az -e "$RSYNC_SSH" \
    "$REPOSITORY_ROOT/Makefile" \
    "$REMOTE_TARGET:$REMOTE_ROOT/Makefile"

echo "Installing the AI-ABR service and reloading Nginx..."
"${SSH_COMMAND[@]}" "${SSH_OPTIONS[@]}" "$REMOTE_TARGET" bash -s -- \
    "$REMOTE_ROOT" "$REMOTE_UV_BIN" "$API_PORT" "$WEB_HTTP_PORT" "$WEB_HTTPS_PORT" \
    "$DATA_CENTER_HTTP_PORT" "$DATA_CENTER_ALLOWED_CIDRS" \
    "$SERVER_NAME" "$SSL_CERTIFICATE" "$SSL_CERTIFICATE_KEY" \
    "$AI_ABR_PORT" <<'REMOTE_SCRIPT'
set -euo pipefail

remote_root="$1"
uv_bin="$2"
api_port="$3"
web_http_port="$4"
web_https_port="$5"
data_center_http_port="$6"
data_center_allowed_cidrs="$7"
server_name="$8"
ssl_certificate="$9"
ssl_certificate_key="${10}"
ai_abr_port="${11}"

cd "$remote_root"
AI_ABR_PORT="$ai_abr_port" \
UV_BIN="$uv_bin" \
bash deploy/ai-abr.sh

API_PORT="$api_port" \
WEB_HTTP_PORT="$web_http_port" \
WEB_HTTPS_PORT="$web_https_port" \
DATA_CENTER_HTTP_PORT="$data_center_http_port" \
DATA_CENTER_ALLOWED_CIDRS="$data_center_allowed_cidrs" \
AI_ABR_PORT="$ai_abr_port" \
WEB_ENABLE_HTTPS=true \
WEB_SKIP_BUILD=true \
SERVER_NAME="$server_name" \
SSL_CERTIFICATE="$ssl_certificate" \
SSL_CERTIFICATE_KEY="$ssl_certificate_key" \
bash deploy/web.sh

systemctl is-active --quiet production-ai-abr.service
systemctl is-active --quiet nginx.service

for attempt in $(seq 1 30); do
    if curl --fail --silent "http://127.0.0.1:$ai_abr_port/api/health" >/dev/null; then
        echo "Targeted AI-ABR deployment completed"
        exit 0
    fi
    sleep 1
done

echo "AI-ABR health check failed after 30 seconds"
systemctl --no-pager status production-ai-abr.service || true
exit 1
REMOTE_SCRIPT

echo "Remote AI-ABR deployment completed: $REMOTE_TARGET:$REMOTE_ROOT"
