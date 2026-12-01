# ai-abr

Soak runner, process supervisor, and lab web app for Opentrons Flex assay robots. Each robot driver attaches to the robot's on-device display (ODD), starts a protocol, waits for it to finish, and alternates with the matching reverse protocol. When a run ends, sandboxed agents write a summary report or update Jira with a comment or new bug.

Read [the engineering handoff](ENGINEERING_HANDOFF.md) for the full architecture of the runner, the orchestrator, and the specialist agents.

## Setup

Install these prerequisites before you run setup:

- [uv](https://docs.astral.sh/uv/getting-started/installation/) for the Python environment.
- Node 22 for the web app in `web/`. When system Node is older than 22, `make` downloads Node 22 into `.node/` and uses that copy.
- `ffmpeg` on `PATH` if you want error camera clips.

Run setup and copy the environment template:

```bash
make setup
cp example.env .env
```

`make setup` runs `make setup-backend` and `make setup-frontend`. `make setup-backend` creates `.venv`, installs `requirements.txt`, and installs Playwright Chromium. `make setup-frontend` runs `npm ci` in `web/`.

Fill in `.env` using `example.env` as the reference:

- `OPENAI_API_KEY`: required for chat and specialist agents. The web server starts without this key, and chat returns `503 model is not configured` until you set it.
- `OPENAI_BASE_URL`: optional override when the orchestrator config does not set `model.base_url`.
- `JIRA_EMAIL` and `JIRA_API_TOKEN`: required to search Jira, comment on matching bugs, and file new error tickets.
- `GITHUB_PERSONAL_ACCESS_TOKEN`: read access to `Opentrons/opentrons` for the release-change agent, the automation release watcher, and `.cursor/mcp.json`.
- `ABR_DEFAULT_ROLE`: role assigned to new accounts created on the login page. Valid values are `manager`, `developer`, `operator`, and `admin`. The default is `operator`.
- `ABR_VIDEO_MONITOR`: set to `0` to turn off built-in camera clip capture. The default is `1`.

Each robot must accept connections on these endpoints:

- Port `9223` for the ODD over Chrome DevTools Protocol (CDP).
- Port `31950` for the robot HTTP API and the HLS camera stream.
- SSH as `root@<robot-ip>` for the Weston journal, `/etc/VERSION.json`, protocol source downloads, memory samples, and browser terminals.

On Linux, robot agents run their shell in a [bubblewrap](https://github.com/containers/bubblewrap) jail and refuse to start if `bwrap` is missing (`apt install bubblewrap`). The jail shares the network, makes the host read-only except the agent's workspace, and hides `~`, the state directory, `/tmp`, `.env`, `database/`, and other processes. macOS uses Seatbelt instead.

## Start the lab app

Start the backend and frontend with one command:

```bash
make app
```

`make app` behaves differently on a development machine and on the lab Raspberry Pi:

- On a development machine, `make app` runs `make dev`. That target starts the backend on port `8765` and the Vite dev server at `http://127.0.0.1:5173`. The Vite server proxies `/api` to port `8765`. Press Ctrl-C to stop both.
- On a host where systemd runs `abr-orchestrator.service`, `make app` builds `web/dist` and restarts `abr-orchestrator.service` on port `8765`. Run `git pull` first because `make app` does not fetch code.
- On a systemd host, `make app` does not restart `abr-runner.service` because a restart stops every supervised driver. Run `make app RUNNER=1` only when no soaks run.

You can also start each side alone:

- Run `make backend` to activate `.venv` and start `python -m abr_orchestrator serve` on port `8765`.
- Run `make frontend` to start `npm run dev --prefix web` at `http://127.0.0.1:5173`.

By default, `abr_orchestrator` runs an embedded runner thread with `ABR_EMBED_RUNNER=1`. Set `ABR_EMBED_RUNNER=0` when `abr-runner.service` supervises drivers separately.

### Sandbox isolation (Pi host setup)

On Linux the orchestrator agent's shell runs as `$ABR_SANDBOX_USER` through `sudo -u`. `abr-orchestrator.service` sets it to `abr-sandbox`. If the variable is unset off macOS, the server refuses to start a chat sandbox.

These steps were applied to the lab Pi on 2026-12-01. On the Pi the repo is `/opt/abr`, and the service user `abr` has its home at `/var/lib/abr`. The Pi's installed unit differs from `deploy/systemd/abr-orchestrator.service`, so it gets the variable from the drop-in `/etc/systemd/system/abr-orchestrator.service.d/sandbox.conf` (`[Service]` / `Environment=ABR_SANDBOX_USER=abr-sandbox`). On a new host, run them once as root:

```bash
useradd --system --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin abr-sandbox
install -m 0440 -o root -g root /opt/abr/deploy/sudoers.d/abr-sandbox /etc/sudoers.d/abr-sandbox && visudo -c
# /var/lib/abr is 700 today. 711 lets abr-sandbox reach scratch/ and runs/, but it also exposes
# every other-readable file inside, so the next three lines are mandatory with it.
chmod 600 /var/lib/abr/*.db*
chmod 700 /var/lib/abr/traces
[ -d /var/lib/abr/.ssh ] && chown -R abr:abr /var/lib/abr/.ssh && chmod 700 /var/lib/abr/.ssh   # lab SSH key
chmod 711 /var/lib/abr
chgrp abr-sandbox /var/lib/abr/scratch && chmod 1770 /var/lib/abr/scratch   # agent may write here, not rename .agents
```

Do not `chmod 600 /opt/abr/.env` on the Pi. It is `admin:admin 640` with the ACL `group:abr:rw-` and `other::---`. A `chmod` resets the ACL mask, so `abr` would lose read access and the server would fail on restart. `other::---` already denies `abr-sandbox`. On a host where `.env` is other-readable, remove that access without touching the service user's entry. Either way, confirm `sudo -u abr-sandbox cat /opt/abr/.env >/dev/null` fails and `sudo -u abr cat /opt/abr/.env >/dev/null` succeeds.

The unit's `UMask=0002` drop-in makes new state files other-readable, so recheck modes in `/var/lib/abr` when a new file appears there.

Block all outbound traffic from `abr-sandbox`, loopback included, so it cannot reach the API on `127.0.0.1:8765` or the internet. The Pi has nftables, so append this to `/etc/nftables.conf` and run `systemctl enable --now nftables`:

```
table inet abr_sandbox {
  chain output {
    type filter hook output priority 0; policy accept;
    meta skuid "abr-sandbox" reject
  }
}
```

The Pi has no iptables. On other hosts that use iptables, run `iptables -A OUTPUT -m owner --uid-owner abr-sandbox -j REJECT` and the same `ip6tables` command, then persist them with `netfilter-persistent save`.

To check the setup, restart `abr-orchestrator.service`, then run this from `/opt/abr` as root. It should print `ok`:

```bash
runuser -u abr -- env ABR_SANDBOX_USER=abr-sandbox ABR_STATE_DIR=/var/lib/abr .venv/bin/python tests/test_sandbox.py
```

### Accounts and roles

Open the app in a browser and register with a username and password. Anyone who can reach the app can register. The first registered account claims any existing unowned chats, reports, robot notes, and automations.

Chats, reports, robot notes, automations, pinned items, display name, and interface language belong to your account. The fleet list, live robot status, and run history are shared across all accounts.

Your role controls which actions you can run:

- `manager`: view the fleet, runs, summaries, and chat, and watch touchscreens in view-only mode.
- `developer`: manager access plus start drivers, add or delete fleet robots, manage automations, request driver code fixes, open Chrome DevTools, and tap touchscreens.
- `operator` and `admin`: developer access plus stop drivers, file Jira tickets, and run screen fixes.

There is no email password reset. To reset a password on the server, run:

```bash
python -m abr_orchestrator reset-password <username>
```

That command sets a new password and signs the user out of all sessions.

## Lab UI

The web app has six pages and a collapsible side panel:

- **Chat**: Ask the orchestrator agent about live robots, runs, failures, or software releases. The orchestrator deploys background sub-agents for run summaries, Jira tickets, release-change analysis, driver code fixes, and screen fixes. Write and destructive actions pause for confirmation on an approval card.
- **Fleet**: View live robot status, recent protocol runs, and 7-day Jira tickets. Search by name or IP, pin robots to the top, remove robots, or click **Add robot** to discover a robot by IP from `/health`. Open any robot to start a `24/7` or `12/7` driver, stop an active driver, or download protocol source files over SSH. Each robot page also holds personal notes sent with every chat about that robot, plus links to its touchscreen and terminal.
- **Runs**: Filter fleet protocol runs and driver runs by robot, status, and source. Open a protocol run for its step list, errors, and deck setup. Open a driver run for stdout, stderr, events, tickets, and summaries.
- **Automations**: Create scheduled or release-triggered driver runs with optional runtime parameter overrides. See [Automations](#automations).
- **Reports**: Search and filter markdown reports and attached protocol files from your chats. Download any report as Markdown or PDF.
- **Settings**: Update your display name and switch the interface between English and Simplified Chinese.

### Touchscreens and robot terminals

You can open a robot's touchscreen or root shell in the side panel:

- To view or tap a touchscreen, open a robot from **Fleet** and click **Open screen**. You can also open a new tab in the side panel and pick **Touchscreens**. The panel streams frames over CDP on port `9223` and relays clicks, drags, and scrolls as taps. Managers have view-only access. When a driver runs on the robot, the screen starts in view-only mode until you click **Take control**. Click the DevTools button on the toolbar to open Chrome DevTools served by the robot, like the [devtool-helper](https://github.com/Opentrons/devtool-helper) extension.
- To open a shell as `root@<robot-ip>`, open a robot from **Fleet** and click **Open terminal**. You can also pick **Terminal** on the side panel's new-tab screen. The server runs the host `ssh` binary with your lab key and `~/.ssh/config`. A robot that refuses the key shows `Permission denied (publickey)`. You can open multiple terminals per robot. Switch tabs to keep a shell alive, and close the tab or reload the page to end the shell.

## Automations

The **Automations** page lets you build multi-step workflows that start drivers for selected robots. Pick one or more robots that have drivers, choose a `24/7` or `12/7` shift, and choose a `forward`, `reverse`, `next`, or `resume` start mode. Then configure any of these options:

- **On a schedule**: Pick a repeat preset or enter a five-field cron expression in lab time: `minute hour day month weekday`. At each match, the runner queues every selected robot's driver. Any robot whose driver is already queued or running is skipped.
- **When Opentrons publishes a new release**: The runner polls [Opentrons releases](https://github.com/Opentrons/opentrons/releases) every 10 minutes for a newer Flex release, which is a `v*` tag with an `ot3-system` zip. When a newer release appears, selected robots queue a driver that installs the zip through `/server/update/*`. That driver waits for `/health` to report the new version, then starts the soak loop. A robot already on that version or newer skips the update. If a driver is active on a robot, the release update queues behind it and runs after that driver stops. The runner records the first release it sees as a baseline, so this option waits for the next published release. Set `GITHUB_PERSONAL_ACCESS_TOKEN` to avoid GitHub's anonymous rate limit.
- **Parameters**: View the runtime parameters of each robot's forward and reverse protocol from its latest analysis. Only changed values are saved. When a driver runs with changed values, it taps the protocol row and creates the run over port `31950`. That request sends the changed values plus the CSV file the protocol last used, and skips the parameter setup screens. Unchanged protocols launch through the ODD as usual.

Automations fire inside `abr-runner` or the embedded runner, so a runner must stay up for schedules and release checks to run. Click **Run now** to queue an automation immediately.

## Camera monitor

While the web server runs, a background watcher monitors every robot listed in `ROBOTS` in `abr_runner/runner.py`. During an active run, `ffmpeg` keeps a rolling buffer from `http://<robot-ip>:31950/hls/stream.m3u8`.

When a run enters error recovery, fails, or hits a command error, the watcher writes an incident folder under `abr_videos/`. Each folder holds the mp4 clip, `incident.json`, and the robot's log zip. By default, each clip covers 120 seconds before the error and 10 seconds after it.

If `ffmpeg` is not on `PATH`, or if a robot's camera or live video is off, the watcher logs the reason and skips the clip. Set `ABR_VIDEO_MONITOR=0` to turn off the built-in watcher. To run the watcher without the web server, run `make monitor` or `python -m monitor`. Do not run `make monitor` while the web server already monitors cameras.

## How a soak loop works

```text
python3 main.py <robot> [24/7|12/7] [forward|reverse|resume|next]
        │
        ▼
protocol_runs/<robot>.py  →  utils/soak.py
        │
        ├─ connect(ip)              attach to the ODD over CDP (:9223)
        ├─ Launch(...).run()        tap through setup and start the protocol
        ├─ wait_for_run_outcome()   completed | error | recovery
        ├─ summary or Jira agent    completed: summary report, error: Jira bug or comment
        └─ reset()                  return to #/dashboard, then start the other leg
```

Each soak driver runs these six steps in a loop:

1. `main.py` imports `protocol_runs.<robot>` and calls `run()`. That function calls `utils.soak.soak` with the robot's forward and reverse `Launch` pair.
2. `connect` attaches Playwright to the Flex's existing Chromium on port `9223`. A fresh start resets the display to `#/dashboard` and opens `#/protocols`.
3. `Launch` finds the protocol row by display name and Date Added, walks the setup screens, and starts the run. If a control does not appear within `ABR_STEP_TIMEOUT_S`, which defaults to 600 seconds, the driver runs up to two screen agents and then stops with `StepError`.
4. `wait_for_run_outcome` waits until the ODD shows `Launch recovery mode` or a run summary such as `Run completed`, `Run failed`, `Run canceled`, or their warning variants.
5. On a completed run, the summary agent writes a markdown report in `sandbox/summaries/` in the background. On an error, the Jira agent searches RQA bugs under epic `RQA-6052`, comments on a match, or files a new bug with logs attached. On `Launch recovery mode`, the Jira agent tickets the run and the driver stops with `RecoveryPause` so a person can recover or cancel the run on the robot.
6. `reset` returns the display to `#/dashboard` and opens `#/protocols` for the other leg. It spawns up to `ABR_MAX_DASHBOARD_AGENTS` dashboard agents, which defaults to 10, and then stops with `DashboardError`.

`utils/checkpoint.py` writes the current leg, phase, step, and error to `<state>/drivers/<ip>.json`. `<state>` defaults to `~/.local/share/abr` or `ABR_STATE_DIR`. Pass `resume` to continue from that checkpoint, wait on a paused recovery run, and skip a duplicate ticket. The `12/7` shift stops before a protocol whose median past duration on that robot would pass 12 hours.

## Run from the command line

`make setup` runs in a subshell that exits when setup finishes. Activate the virtualenv in your shell before you run Python commands:

```bash
source .venv/bin/activate
```

Start a robot driver directly:

```bash
python3 main.py abr5
```

Press Ctrl-C to stop the driver. Pass a `24/7` or `12/7` shift and a `forward`, `reverse`, `resume`, or `next` start mode to override the defaults:

```bash
python3 main.py abr5 24/7 resume
```

`resume` continues from `<state>/drivers/<ip>.json` and waits on a run that is still active on the robot. `next` reads the robot's latest run and starts the protocol that did not run last. A fresh start resets the display first and stops with `DashboardError` if a modal cannot be cleared.

Collect a robot's logs directly:

```bash
python3 logs/robot_logs.py <robot-ip> <storage-directory>
```

You can also run the runner and orchestrator CLIs from the terminal:

```bash
python -m abr_runner scripts
python -m abr_runner status
python -m abr_orchestrator chat
```

## Docker

Build and start the containerized app:

```bash
docker compose up --build
```

The UI is served at `http://127.0.0.1:8765`. Docker Compose reads `.env` at runtime and does not copy it into the image. Driver state, logs, summaries, and agent workspaces live in Docker volumes. Mount your lab SSH key at `/home/abr/.ssh` when you need the Weston journal, protocol downloads, or robot terminals. The default `Dockerfile` does not install `ffmpeg`, so camera clip capture is off inside the container.

The image sets `ABR_SANDBOX_USER=abr-sandbox` so the orchestrator agent's shell drops privileges, but the container does not block that user's egress. Apply the [Sandbox isolation](#sandbox-isolation-pi-host-setup) nftables/iptables rules (or an equivalent Compose network policy) before exposing the container, or a dropped shell can still reach the API on `127.0.0.1:8765` and the internet.

## Add or change a robot

You can monitor a robot in the UI or add a full soak driver in code.

To monitor a robot without a driver, open **Fleet**, click **Add robot**, and enter its IPv4 address. The server reads the robot's name and software version from port `31950`.

To add or update a soak driver, copy a file in `protocol_runs/` and configure these values:

- `ROBOT_IP`: the robot's IPv4 address. Add the driver and IP to `CATALOG` in `abr_runner/runner.py`, and add the robot to `ROBOTS` there if it is new. Run `python tests/test_drivers.py` to check that `CATALOG` and `ROBOTS` match `protocol_runs/`.
- `START_PROTOCOL` and `REVERSE_PROTOCOL`: the exact names shown on the robot's protocol list. Upload both protocols to the robot before you start the driver.
- Date Added string passed to `Launch`: text from that row's Date Added cell so the driver picks the right upload when protocol names repeat.

Configure `Launch` keyword arguments to match how the protocol's setup screens behave:

| Argument | Default | What it does |
|---|---|---|
| `confirm_values` | `True` | Tap **Confirm values** during setup |
| `apply_offsets` | `True` | Open **Labware offsets** and tap **Apply offsets**. From 10.2 the robot applies them itself; the screen says **Offsets applied** and the driver goes back |
| `proceed_to_run` | `True` | Tap **Proceed to run** after **Start run**, if it comes up before the run screen |
| `confirm_placements` | `False` | Open **Labware & liquids** and tap **Confirm placements** |
| `camera` | `None` | `{enabled, live_video, error_image_capture}`: set those rows on the run-setup **Camera** screen (10.2+), tap **Confirm preferences** if it is there, then go back. A missing key is left as it is |
| `setup_steps` | `[]` | Extra taps after **Start setup**, such as CSV pickers or back buttons |
| `rtp` | `{}` | Runtime parameter values. The run is created over the robot HTTP API with them, as for an automation; an automation's values win |

`abr1` and `abr2` use `setup_steps` to pick a CSV file. Protocols that skip confirmation, offsets, or the proceed screen set the matching flag to `False`.

## Repo layout

There are 10 robot drivers in `protocol_runs/` at this commit. List them with `find protocol_runs -maxdepth 1 -name '*.py' ! -name '__init__.py' | sort`.

| Path | Purpose |
|---|---|
| `main.py` | CLI entry point that loads `protocol_runs.<robot>` and starts the soak loop |
| `protocol_runs/` | One driver per robot with IP, protocol names, upload dates, and setup flags |
| `utils/` | Shared driver helpers: `soak.py`, `checkpoint.py`, `launch.py`, `shift.py`, `update.py`, `page.py`, and `ripgrep.py` |
| `agent/` | Sandboxed specialist agents: summary, Jira, release-change, error, dashboard, screen, driver, and general |
| `abr_runner/` | Driver process supervisor, SQLite registry in `registry.db`, schedules, and automations in `automations.py` |
| `abr_orchestrator/` | Orchestrator chat agent, FastAPI web API, accounts, ODD screen relay, and SSH terminal relay |
| `monitor/` | Rolling HLS camera buffer and error clip watcher |
| `logs/` | Robot log collector, recovery image, protocol intent, and run-id cache in `artifact_cache.py` |
| `ticketing/` | Jira search, repeat-bug comments, issue creation, and file attachments |
| `database/` | Headless agent chat history helpers backed by `orchestrator.db` |
| `sandbox/skills/` | Skill instructions for the specialist agents and the orchestrator |
| `web/` | React lab UI. Interface strings live in `web/src/locales/`. See [how to update translations](how_to_update_translations.md) |
| `deploy/` | Systemd units `abr-orchestrator.service` and `abr-runner.service`, plus `config-examples/orchestrator.yaml` |
| `tests/` | Unit and driver test suites |
