#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPOSITORY_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
AI_ABR_ROOT="$REPOSITORY_ROOT/apps/ai-abr"
AI_ABR_PORT="${AI_ABR_PORT:-8765}"
UV_BIN="${UV_BIN:-$(command -v uv || true)}"
SERVICE_NAME="production-ai-abr"
SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}.service"
STATE_DIR="${AI_ABR_STATE_DIR:-/var/lib/production-platform/ai-abr}"
ENV_FILE="$AI_ABR_ROOT/.env"
VENV_DIR="$AI_ABR_ROOT/.venv"
PYTHON="${AI_ABR_PYTHON:-python3}"
# Set to 1 by deploy/staging to run the service in the foreground without systemd.
AI_ABR_NO_SYSTEMD="${AI_ABR_NO_SYSTEMD:-0}"

if [ "$(id -u)" -ne 0 ]; then
    echo "ai-abr.sh must run as root"
    exit 1
fi

if [[ ! "$AI_ABR_PORT" =~ ^[0-9]+$ ]] || (( AI_ABR_PORT < 1 || AI_ABR_PORT > 65535 )); then
    echo "AI_ABR_PORT must be a valid TCP port"
    exit 1
fi

if [ ! -f "$AI_ABR_ROOT/web/dist/index.html" ]; then
    echo "AI-ABR frontend is not built: $AI_ABR_ROOT/web/dist/index.html is missing"
    exit 1
fi

if [ ! -f "$AI_ABR_ROOT/requirements.txt" ]; then
    echo "AI-ABR requirements.txt is missing"
    exit 1
fi

if ! command -v "$PYTHON" >/dev/null 2>&1; then
    echo "Error: $PYTHON is required"
    exit 1
fi

# Agent shell runs as this unprivileged user (see ABR_SANDBOX_USER in the unit).
SANDBOX_USER="abr-sandbox"
if ! id -u "$SANDBOX_USER" >/dev/null 2>&1; then
    useradd --system --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin "$SANDBOX_USER"
fi
visudo -cf "$AI_ABR_ROOT/deploy/sudoers.d/abr-sandbox"
install -m 0440 -o root -g root "$AI_ABR_ROOT/deploy/sudoers.d/abr-sandbox" /etc/sudoers.d/abr-sandbox

mkdir -p \
    "$STATE_DIR" \
    "$STATE_DIR/scratch" \
    "$AI_ABR_ROOT/sandbox/logs" \
    "$AI_ABR_ROOT/sandbox/summaries" \
    "$AI_ABR_ROOT/sandbox/workspaces" \
    "$AI_ABR_ROOT/sandbox/bin"
# 711 lets the sandbox user reach scratch/ without listing the state dir.
chmod 711 "$STATE_DIR"
# The service creates these databases on first start with the default umask (022). The
# 711 state dir then lets abr-sandbox read them. Create them now at 600 so the service
# opens existing files, and SQLite gives its -wal and -shm files the same mode.
for db in registry.db orchestrator.db; do
    [ -e "$STATE_DIR/$db" ] || install -m 600 -o root -g root /dev/null "$STATE_DIR/$db"
done
chmod 600 "$STATE_DIR"/*.db* 2>/dev/null || true
chgrp "$SANDBOX_USER" "$STATE_DIR/scratch"
chmod 1770 "$STATE_DIR/scratch"

if [ ! -f "$ENV_FILE" ]; then
    if [ -f "$AI_ABR_ROOT/example.env" ]; then
        cp "$AI_ABR_ROOT/example.env" "$ENV_FILE"
    else
        touch "$ENV_FILE"
    fi
    # Camera clips need ffmpeg, which is not part of this host's production image.
    if ! grep -q '^ABR_VIDEO_MONITOR=' "$ENV_FILE"; then
        printf '\nABR_VIDEO_MONITOR=0\n' >> "$ENV_FILE"
    else
        sed -i 's/^ABR_VIDEO_MONITOR=.*/ABR_VIDEO_MONITOR=0/' "$ENV_FILE"
    fi
fi
chmod 600 "$ENV_FILE"

# Chat creates a sandbox on every turn and looks for `rg`. If it is missing, the
# orchestrator tries to download ripgrep from GitHub, which often 404s or hangs
# on this office network and fails the turn.
if ! command -v rg >/dev/null 2>&1; then
    copied=""
    for path in \
        /usr/local/bin/rg \
        /usr/share/code/resources/app/node_modules/@vscode/ripgrep/bin/rg \
        /root/.vscode-server/cli/servers/*/server/node_modules/@vscode/ripgrep/bin/rg
    do
        if [ -x "$path" ]; then
            install -D -m 755 "$path" /usr/local/bin/rg
            copied="$path"
            break
        fi
    done
    if [ -n "$copied" ]; then
        echo "Installed rg to /usr/local/bin/rg from $copied"
    else
        echo "Warning: rg is not on PATH. Chat will still start, but the sandbox cannot use ripgrep until it is installed."
    fi
fi

if [ -n "$UV_BIN" ] && [ -x "$UV_BIN" ]; then
    if [ ! -x "$VENV_DIR/bin/python" ]; then
        "$UV_BIN" venv --python "$PYTHON" "$VENV_DIR"
    fi
    "$UV_BIN" pip install --python "$VENV_DIR/bin/python" -r "$AI_ABR_ROOT/requirements.txt"
else
    if [ ! -x "$VENV_DIR/bin/python" ]; then
        "$PYTHON" -m venv "$VENV_DIR"
    fi
    "$VENV_DIR/bin/pip" install -r "$AI_ABR_ROOT/requirements.txt"
fi

PYTHONPATH="$AI_ABR_ROOT" ABR_REPO="$AI_ABR_ROOT" ABR_STATE_DIR="$STATE_DIR" \
    "$VENV_DIR/bin/python" -c "import abr_orchestrator.api, agent.agent_runner, agent.workspace, logs.log, logs.artifact_cache, logs.robot_logs, logs.token_count, monitor.incident, ticketing.jira"

# Single source of truth for the service environment and command. The systemd
# unit and the no-systemd staging run below both use these, so they cannot drift.
UNIT_ENVIRONMENT=(
    "PYTHONUNBUFFERED=1"
    "PYTHONPATH=$AI_ABR_ROOT"
    "ABR_REPO=$AI_ABR_ROOT"
    "ABR_STATE_DIR=$STATE_DIR"
    "ABR_EMBED_RUNNER=1"
    "ABR_SANDBOX_USER=$SANDBOX_USER"
    "ABR_VIDEO_MONITOR=0"
)
EXEC_START="$VENV_DIR/bin/uvicorn abr_orchestrator.api:app --host 127.0.0.1 --port $AI_ABR_PORT --workers 1 --proxy-headers --forwarded-allow-ips=127.0.0.1"

unit_environment_lines() {
    local entry
    for entry in "${UNIT_ENVIRONMENT[@]}"; do
        printf 'Environment=%s\n' "$entry"
    done
}

mkdir -p "$(dirname "$SERVICE_FILE")"
cat > "$SERVICE_FILE" <<UNIT
[Unit]
Description=AI-ABR orchestrator
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=root
WorkingDirectory=$AI_ABR_ROOT
EnvironmentFile=-$ENV_FILE
$(unit_environment_lines)
ExecStart=$EXEC_START
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT

if [ "$AI_ABR_NO_SYSTEMD" = "1" ]; then
    # Local staging (deploy/staging) has no systemd. Run exactly what the unit would
    # run: same user (root), working directory, environment and command.
    cd "$AI_ABR_ROOT"
    for entry in "${UNIT_ENVIRONMENT[@]}"; do
        export "$entry"
    done
    # systemd's EnvironmentFile= overrides Environment=, so .env is applied last.
    while IFS= read -r line || [ -n "$line" ]; do
        line="${line%$'\r'}"
        [[ "$line" =~ ^[[:space:]]*([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]] || continue
        key="${BASH_REMATCH[1]}"
        value="${BASH_REMATCH[2]}"
        if [[ "$value" =~ ^\"(.*)\"$ ]] || [[ "$value" =~ ^\'(.*)\'$ ]]; then
            value="${BASH_REMATCH[1]}"
        fi
        export "$key=$value"
    done < "$ENV_FILE"
    echo "AI-ABR starting on 127.0.0.1:$AI_ABR_PORT (no systemd; staging)"
    # shellcheck disable=SC2086
    exec $EXEC_START
fi

systemctl daemon-reload
systemctl enable "$SERVICE_NAME"
systemctl restart "$SERVICE_NAME"
systemctl --no-pager --lines=20 status "$SERVICE_NAME"

for attempt in $(seq 1 30); do
    if curl --fail --silent "http://127.0.0.1:$AI_ABR_PORT/api/health" >/dev/null; then
        echo "AI-ABR deployed on 127.0.0.1:$AI_ABR_PORT (systemd $SERVICE_NAME)"
        exit 0
    fi
    sleep 1
done

echo "AI-ABR health check failed after 30 seconds"
systemctl --no-pager status "$SERVICE_NAME" || true
journalctl -u "$SERVICE_NAME" -n 80 --no-pager || true
exit 1
