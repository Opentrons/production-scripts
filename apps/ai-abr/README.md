# ai-abr

Soak runner, process supervisor, and lab web app for Opentrons Flex assay robots. Each robot driver attaches to the robot's on-device display (ODD), starts a protocol, waits for it to finish, and loops according to the driver's configuration. When a run ends, sandboxed agents write a summary report or update Jira with a comment or new bug.

Read [the engineering handoff](ENGINEERING_HANDOFF.md) for the architecture of the runner, the orchestrator, and the specialist agents.

## Setup

Install these prerequisites before you run setup:

- [uv](https://docs.astral.sh/uv/getting-started/installation/) for the Python environment.
- Node 22 for the web app in `web/`. When system Node is older than 22, `make` downloads Node 22 into `.node/` and uses that copy.
- `ffmpeg` on `PATH` if you want error camera clips.
- [bubblewrap](https://github.com/containers/bubblewrap) (`apt install bubblewrap`) on Linux hosts. Specialist agents run their shell inside a `bwrap` jail and refuse to start if `bwrap` is missing. The jail shares the network, mounts the host read-only except the agent workspace, unshares process IDs, and hides `~`, the state directory, `/tmp`, `.env`, and `database/`. macOS uses Seatbelt instead.

Run setup and copy the environment template:

```bash
make setup
cp example.env .env
```

`make setup` runs `make setup-backend` and `make setup-frontend`. `make setup-backend` creates `.venv`, installs `requirements.txt`, and installs Playwright Chromium. `make setup-frontend` runs `npm ci` in `web/`.

Fill in `.env` using `example.env` as the reference:

- `OPENAI_API_KEY`: required for chat and specialist agents. The web server starts without this key, and chat returns `503 model is not configured` until you set it.
- `OPENAI_BASE_URL`: optional override for `model.base_url` in the orchestrator config. Use the provider's OpenAI-compatible root, including `/v1` when required (for example `https://api.deepseek.com/v1`). `ABR_BEDROCK_BASE_URL` still wins if set.
- `OPENAI_MODEL`: optional override for `model.model_id`. Set this when `OPENAI_BASE_URL` points at a provider that does not accept the yaml model id (DeepSeek currently lists `deepseek-flash` and `deepseek-v4-pro`).
- `JIRA_EMAIL` and `JIRA_API_TOKEN`: required to search Jira, comment on matching bugs, and file new error tickets.
- `GITHUB_PERSONAL_ACCESS_TOKEN`: read access to `Opentrons/opentrons` for the release-change agent, the automation release watcher, and `.cursor/mcp.json`.
- `ABR_DEFAULT_ROLE`: role assigned to new accounts created on the login page. Valid values are `manager`, `developer`, `operator`, and `admin`. The default is `operator`.
- `ABR_VIDEO_MONITOR`: set to `0` to turn off built-in camera clip capture. The default is `1`.

Each robot must accept connections on these endpoints:

- Port `9223` for the ODD over Chrome DevTools Protocol (CDP).
- Port `31950` for the robot HTTP API and the HLS camera stream.
- SSH as `root@<robot-ip>` for the Weston journal, `/etc/VERSION.json`, protocol source downloads, memory samples, and browser terminals.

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

### Sandbox isolation on Linux hosts

On Linux, the orchestrator agent's shell runs as `$ABR_SANDBOX_USER` through `sudo -u`. `deploy/systemd/abr-orchestrator.service` sets `ABR_SANDBOX_USER` to `abr-sandbox`. When `ABR_SANDBOX_USER` is unset off macOS, the server refuses to start a chat sandbox.

The lab Raspberry Pi already has these steps applied as of 2026-12-01. On the Pi, the repo lives at `/opt/abr`, and the service user `abr` has its home at `/var/lib/abr`. The Pi's installed unit differs from `deploy/systemd/abr-orchestrator.service`, so it reads the variable from the drop-in file `/etc/systemd/system/abr-orchestrator.service.d/sandbox.conf` with `Environment=ABR_SANDBOX_USER=abr-sandbox` under `[Service]`.

On a new Linux host, run these commands once as root:

```bash
useradd --system --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin abr-sandbox
install -m 0440 -o root -g root /opt/abr/deploy/sudoers.d/abr-sandbox /etc/sudoers.d/abr-sandbox && visudo -c
# Mode 711 lets abr-sandbox traverse /var/lib/abr to reach scratch/ and runs/.
# Restrict sibling files first because 711 exposes any other-readable file inside.
chmod 600 /var/lib/abr/*.db*
chmod 700 /var/lib/abr/traces
[ -d /var/lib/abr/.ssh ] && chown -R abr:abr /var/lib/abr/.ssh && chmod 700 /var/lib/abr/.ssh
chmod 711 /var/lib/abr
chgrp abr-sandbox /var/lib/abr/scratch && chmod 1770 /var/lib/abr/scratch
```

Do not run `chmod 600 /opt/abr/.env` on the Pi. That file is owned by `admin:admin` with mode `640`, an ACL entry `group:abr:rw-`, and `other::---`. Running `chmod` resets the ACL mask, removes read access for `abr`, and breaks server startup. Because `other::---` already denies `abr-sandbox`, no change is needed on the Pi. On another host where `.env` is other-readable, remove other-read access without removing the service user's access. Confirm that `sudo -u abr-sandbox cat /opt/abr/.env >/dev/null` fails and `sudo -u abr cat /opt/abr/.env >/dev/null` succeeds.

The unit's `UMask=0002` drop-in makes new state files other-readable. Check permissions in `/var/lib/abr` whenever a new file is created there.

Block all outbound traffic from `abr-sandbox`, including loopback, so the shell cannot reach the API on `127.0.0.1:8765` or the internet. On hosts with `nftables`, append this table to `/etc/nftables.conf` and run `systemctl enable --now nftables`:

```text
table inet abr_sandbox {
	chain output {
		type filter hook output priority 0; policy accept;
		meta skuid "abr-sandbox" reject
	}
}
```

On hosts that use `iptables` instead of `nftables`, run `iptables -A OUTPUT -m owner --uid-owner abr-sandbox -j REJECT` and the matching `ip6tables` command, then run `netfilter-persistent save`.

Restart `abr-orchestrator.service` and verify the sandbox from `/opt/abr` as root. The check should print `ok`:

```bash
runuser -u abr -- env ABR_SANDBOX_USER=abr-sandbox ABR_STATE_DIR=/var/lib/abr .venv/bin/python tests/test_sandbox.py
```

### Accounts and roles

Open the app in a browser and register with a username and password. Anyone who can reach the app can register. The first registered account claims any existing unowned chats, reports, robot notes, automations, and custom drivers.

Chats, reports, robot notes, automations, custom drivers, pinned items, display name, and interface language belong to your account. The fleet list, live robot status, and run history are shared across all accounts.

Your role controls which actions you can run:

- `manager`: view the fleet, runs, summaries, and chat, watch touchscreens in view-only mode, open robot terminals, and save personal robot notes.
- `developer`: manager access plus start drivers, add or remove fleet robots, manage automations, build spec and Python custom drivers, file Jira tickets, request driver code fixes, open Chrome DevTools, and tap touchscreens.
- `operator`: developer access except Python code custom drivers, plus stop drivers, apply driver code fixes, and run screen fixes.
- `admin`: full access to every action, including Python code custom drivers, stopping drivers, applying driver code fixes, and screen fixes.

There is no email password reset. To reset a password on the server, run:

```bash
python -m abr_orchestrator reset-password <username>
```

That command sets a new password and signs the user out of all sessions.

## Lab UI

The web app has seven pages, a collapsible side panel, and a mobile navigation drawer on small screens:

- **Chat**: Ask the orchestrator agent about live robots, runs, failures, or software releases. The orchestrator deploys background sub-agents for run summaries, Jira tickets, release-change analysis, driver code fixes, screen fixes, and custom drivers. Write and destructive actions pause for confirmation on an approval card. Use the menu on each sidebar chat to pin, unpin, or delete the chat, and rename chats from the title bar.
- **Fleet**: View live robot status, recent protocol runs, and 7-day Jira tickets. Search by name or IP, pin robots to the top, remove robots, or click **Add robot** to discover a robot by IP from `/health`. Open any robot to start a `24/7` or `12/7` built-in or custom driver, stop an active driver, or download protocol source files over SSH. Each robot page shows only start controls or **Stop driver** according to the robot's current state. It also holds personal notes sent with every chat about that robot, plus links to its touchscreen and terminal.
- **Runs**: Filter fleet protocol runs and driver runs by robot, status, and source. Open a protocol run for its step list, errors with Python tracebacks, and deck setup. Open a driver run for stdout, stderr, events, tickets, and summaries.
- **Automations**: Create scheduled or release-triggered runs for built-in or custom drivers with optional runtime parameter overrides. See [Automations](#automations).
- **Custom drivers**: Build, edit, and delete your own soak drivers through the one-page editor or the custom-driver agent. See [Custom drivers](#custom-drivers).
- **Reports**: Search and filter markdown reports and attached protocol files from your chats. Download any report as Markdown or PDF.
- **Settings**: Update your display name and switch the interface between English and Simplified Chinese.

### Touchscreens and robot terminals

You can open a robot's touchscreen or root shell in the side panel:

- To view or tap a touchscreen, open a robot from **Fleet** and click **Open screen**. You can also open a new tab in the side panel and pick **Touchscreens**. The panel streams frames over CDP on port `9223` and relays clicks, drags, and scrolls as taps. Managers have view-only access. When a driver runs on the robot, the screen starts in view-only mode until you click **Take control**. Click the DevTools button on the toolbar to open Chrome DevTools served by the robot, like the [devtool-helper](https://github.com/Opentrons/devtool-helper) extension.
- To open a shell as `root@<robot-ip>`, open a robot from **Fleet** and click **Open terminal**. You can also pick **Terminal** on the side panel's new-tab screen. The server runs the host `ssh` binary with your lab key and `~/.ssh/config`. A robot that refuses the key shows `Permission denied (publickey)`. You can open multiple terminals per robot. Switch tabs to keep a shell alive, and close the tab or reload the page to end the shell.

## Custom drivers

The **Custom drivers** page lets `developer`, `operator`, and `admin` accounts create soak drivers without editing files in `protocol_runs/`. Every custom driver belongs to your account, saves in `registry.db` under `custom_drivers`, and registers immediately as `custom-<driver_id>`. Once saved, the driver appears on that robot's page under **Fleet** and in the **Automations** wizard.

You can build a custom driver in two ways:

- **One-page editor**: Click **New driver**, pick a robot, choose a loop mode, and pick one or two protocols from the robot's live protocol list. You can toggle post-run agents (`Write a run summary` and `File a Jira ticket when a run fails`), setup screen flags (`confirm_values`, `apply_offsets`, `confirm_placements`, and `proceed_to_run`), Opentrons 10.2+ **Camera** preferences (`enabled`, `live_video`, and `error_image_capture`), extra touchscreen taps (`setup_steps`), and runtime parameter overrides (`rtp`).
- **Build with the agent**: Click **Build with the agent** to open a dedicated custom-driver chat. Describe the robot, protocols, loop behavior, setup steps, or camera settings. The agent asks for missing details, then pauses on an approval card before running `build_custom_driver`. Behind the scenes, GPT 6 Luna (`abr_orchestrator/driver_brief.py`) writes a structured brief, and the GPT 6.1 Terra custom-driver agent (`abr_orchestrator/driver_builds.py`) writes either a spec (`custom_driver.json`) or a Python module (`custom_driver.py`). Only `developer` and `admin` accounts can save Python code drivers.

When the custom-driver agent builds a driver and the robot has no active driver and no open protocol run, the agent can inspect the robot's ODD setup screens over CDP to read exact button labels. It closes any idle run it created and returns the display to `#/dashboard`.

Custom drivers support three loop modes:

- **Forward and reverse** (`forward_reverse`): Runs the first protocol, then the second, and repeats until the shift ends.
- **One protocol, repeated** (`single_repeat`): Repeats one protocol until the shift ends.
- **Once** (`once`): Runs the chosen protocol or pair one time and stops.

## Automations

The **Automations** page lets you build multi-step workflows that start built-in or custom drivers for selected robots. Pick one or more robots that have drivers, choose a `24/7` or `12/7` shift, and choose a `forward`, `reverse`, `next`, or `resume` start mode. Then configure any of these options:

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
python3 main.py <robot|custom-id> [24/7|12/7] [forward|reverse|resume|next]
	│
	▼
protocol_runs/<robot>.py or utils/custom_driver.py  →  utils/soak.py
	│
	├─ connect(ip)              attach to the ODD over CDP (:9223)
	├─ Launch(...).run()        tap through setup and start the protocol
	├─ wait_for_run_outcome()   completed, error, or recovery
	├─ summary or Jira agent    completed: summary report, error: Jira bug or comment
	└─ reset()                  return to #/dashboard, then start the next leg
```

Each soak driver runs these six steps in a loop:

1. `main.py` loads `protocol_runs.<robot>` or a registered `custom-<driver_id>` driver through `utils/custom_driver.py`, then calls `utils.soak.soak` with the driver's `Launch` definitions, loop mode, and post-run agent toggles.
2. `connect` attaches Playwright to the Flex's existing Chromium on port `9223`. A fresh start resets the display to `#/dashboard` and opens `#/protocols`.
3. `Launch` finds the protocol row by display name and Date Added, walks the setup screens, and starts the run. On Opentrons 10.2 and newer, `Launch` recognizes auto-applied **Offsets applied** screens, skips **Proceed to run** when **Start run** opens the run screen directly, and applies configured **Camera** preferences. If a control does not appear within `ABR_STEP_TIMEOUT_S`, which defaults to 600 seconds, the driver runs up to two screen agents and then stops with `StepError`.
4. `wait_for_run_outcome` waits until the ODD shows `Launch recovery mode` or a run summary such as `Run completed`, `Run failed`, `Run canceled`, or their warning variants.
5. On a completed run, the summary agent writes a markdown report in `sandbox/summaries/` in the background when enabled. On an error, the Jira agent searches RQA bugs under epic `RQA-6052`, comments on a match, or files a new bug with logs attached when enabled. On `Launch recovery mode`, the Jira agent tickets the run and the driver stops with `RecoveryPause` so a person can recover or cancel the run on the robot.
6. `reset` returns the display to `#/dashboard` and opens `#/protocols` for the next leg. It spawns up to `ABR_MAX_DASHBOARD_AGENTS` dashboard agents, which defaults to 10, and then stops with `DashboardError`.

`utils/checkpoint.py` writes the current leg, phase, step, and error to `<state>/drivers/<ip>.json`. `<state>` defaults to `~/.local/share/abr` or `ABR_STATE_DIR`. Pass `resume` to continue from that checkpoint, wait on a paused recovery run, and skip a duplicate ticket. The `12/7` shift stops before a protocol whose median past duration on that robot would pass 12 hours.

## Run from the command line

`make setup` runs in a subshell that exits when setup finishes. Activate the virtualenv in your shell before you run Python commands:

```bash
source .venv/bin/activate
```

Start a built-in or custom robot driver directly:

```bash
python3 main.py abr5
python3 main.py custom-<driver_id>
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

The image sets `ABR_SANDBOX_USER=abr-sandbox` so the orchestrator agent's shell drops privileges, but the container does not block that user's egress. Apply the [Sandbox isolation on Linux hosts](#sandbox-isolation-on-linux-hosts) `nftables` or `iptables` rules (or an equivalent Compose network policy) before exposing the container. Without egress rules, a dropped shell can still reach the API on `127.0.0.1:8765` and the internet.

## Add or change a robot

You can monitor a robot in the UI, build a custom driver on the **Custom drivers** page, or add a built-in soak driver in code.

To monitor a robot without a driver, open **Fleet**, click **Add robot**, and enter its IPv4 address. The server reads the robot's name and software version from port `31950`.

To add or update a built-in soak driver, copy a file in `protocol_runs/` and configure these values:

- `ROBOT_IP`: the robot's IPv4 address. Add the driver and IP to `CATALOG` in `abr_runner/runner.py`, and add the robot to `ROBOTS` there if it is new. Run `python tests/test_drivers.py` to check that `CATALOG` and `ROBOTS` match `protocol_runs/`.
- `START_PROTOCOL` and `REVERSE_PROTOCOL`: the exact names shown on the robot's protocol list. Upload both protocols to the robot before you start the driver.
- Date Added string passed to `Launch`: text from that row's Date Added cell so the driver picks the right upload when protocol names repeat.

Configure `Launch` keyword arguments to match how the protocol's setup screens behave:

| Argument | Default | What it does |
|---|---|---|
| `confirm_values` | `True` | Tap **Confirm values** during setup |
| `apply_offsets` | `True` | Open **Labware offsets** and tap **Apply offsets**. From 10.2, the robot applies offsets automatically, shows **Offsets applied**, and the driver goes back |
| `proceed_to_run` | `True` | Tap **Proceed to run** after **Start run** when that screen appears before the run screen |
| `confirm_placements` | `False` | Open **Labware & liquids** and tap **Confirm placements** |
| `camera` | `None` | Set `{enabled, live_video, error_image_capture}` on the run-setup **Camera** screen on 10.2+, tap **Confirm preferences** if shown, and go back. Missing keys keep their existing robot setting |
| `setup_steps` | `[]` | Extra taps after **Start setup**, such as CSV pickers or back buttons |
| `rtp` | `{}` | Runtime parameter values sent over the robot HTTP API when creating the run. Values set on an automation override driver values |

`abr1` and `abr2` use `setup_steps` to pick a CSV file. Protocols that skip confirmation, offsets, or the proceed screen set the matching flag to `False`.

## Repo layout

There are 10 built-in robot drivers in `protocol_runs/` at this commit. List them with `find protocol_runs -maxdepth 1 -name '*.py' ! -name '__init__.py' | sort`.

| Path | Purpose |
|---|---|
| `main.py` | CLI entry point that loads `protocol_runs.<robot>` or a `custom-<driver_id>` driver and starts the soak loop |
| `protocol_runs/` | One built-in driver per robot with IP, protocol names, upload dates, and setup flags |
| `utils/` | Shared driver helpers: `soak.py`, `custom_driver.py`, `checkpoint.py`, `launch.py`, `shift.py`, `update.py`, `page.py`, and `ripgrep.py` |
| `agent/` | Sandboxed specialist agents: summary, Jira, release-change, error, dashboard, screen, driver, custom-driver, and general |
| `abr_runner/` | Driver process supervisor, SQLite registry in `registry.db`, custom driver storage in `custom_drivers.py`, schedules, and automations in `automations.py` |
| `abr_orchestrator/` | Orchestrator chat agent, FastAPI web API, accounts, custom-driver brief and builder, ODD screen relay, and SSH terminal relay |
| `monitor/` | Rolling HLS camera buffer and error clip watcher |
| `logs/` | Robot log collector, recovery image, protocol intent, and run-id cache in `artifact_cache.py` |
| `ticketing/` | Jira search, repeat-bug comments, issue creation, and file attachments |
| `database/` | Headless agent chat history helpers backed by `orchestrator.db` |
| `sandbox/skills/` | Skill instructions for the specialist agents and the orchestrator |
| `web/` | React lab UI. Interface strings live in `web/src/locales/`. See [how to update translations](how_to_update_translations.md) |
| `deploy/` | Systemd units `abr-orchestrator.service` and `abr-runner.service`, sudoers rule `sudoers.d/abr-sandbox`, and `config-examples/orchestrator.yaml` |
| `tests/` | Unit, sandbox, and driver test suites |
