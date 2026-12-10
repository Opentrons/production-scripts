# AI-ABR local staging

Test a deployment on your Mac before running it on the server. Staging runs the real
`deploy/ai-abr.sh` (sandbox user, sudoers, state-dir permissions, venv, import check, the
unit's environment and command) and the real `/ai-abr/` nginx block from `deploy/web.sh`,
inside a Debian container.

```bash
cp apps/ai-abr/example.env apps/ai-abr/.env   # set OPENAI_API_KEY (needed for the chatbot)
make staging-up                               # boot + sandbox/chatbot smoke
STAGING_ROBOT_IP="10.14.19.188 10.14.19.159" make staging-up
# ^ same boot, then fleet-add each IP and ask the agent for live status
make staging-test                             # re-run smoke against an already-up container
make staging-down                             # remove the container and its state
```

Requires Docker and Node 22. `make staging-up` builds the frontend with
`VITE_BASE_PATH=/ai-abr/`, the same build `make deploy-ai-abr` ships.

## What it covers

| Check | Catches |
| --- | --- |
| `/ai-abr/` through nginx, built asset paths | wrong base path, proxy and websocket headers |
| Service env (`ABR_SANDBOX_USER`, `ABR_STATE_DIR`, ...) | missing env on the service, the unset-sandbox-user failure |
| `abr-sandbox` cannot read `.env` or the state db, can write `scratch/` | state-dir permissions, sudoers |
| `tests/test_sandbox.py` | sandbox session behavior on Linux |
| Register, chat turn | model key, sandbox creation per turn |
| Robot (with `STAGING_ROBOT_IP`) | For each IP: `:31950`/`:9223` reachable, fleet add, live status, agent chat that must call tools |

## Robot access

Docker Desktop NATs outbound traffic, so robots on your lab or office network are reachable by
IP (not by mDNS name). For SSH features (log collection, terminals) set
`STAGING_SSH_DIR=$HOME/.ssh make staging-up`. The keys are copied into the container with
correct modes and never leave it. Camera clips stay off (`ABR_VIDEO_MONITOR=0`), as on the server.

## How it stays faithful to production

- `deploy/ai-abr.sh` defines the service environment and `ExecStart` once. It writes them into
  the systemd unit, and with `AI_ABR_NO_SYSTEMD=1` it runs the same command in the foreground,
  applying `.env` last like `EnvironmentFile=`.
- `deploy/lib/ai-abr-nginx.sh` holds the `/ai-abr/` block. `web.sh` and staging both source it.

## Limits

- Debian userland, not the server's OS. The systemd unit file is written but not loaded.
- Specialist agents that launch Playwright CLI or Chromium are not set up in this image.
- Changing code: run `make staging-up` again. It re-syncs the repo and restarts the service.
