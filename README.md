# ai-abr

24/7 runner for Opentrons Flex assay robots (ABRs). A driver attaches to a
robot's on-device display, starts a protocol, waits for it to finish, then
starts the matching reverse/reset protocol and repeats. If a run errors, a
sandboxed agent pulls the robot's logs and files a Jira bug before the loop
continues.

## How a 24/7 run works

```
python3 main.py <robot> [24/7|12/7] [forward|reverse|resume|next]
        │
        ▼
protocol_runs/<robot>.py  →  utils/soak.py (the same loop for every robot)
        │
        ├─ connect(ip)              attach to the ODD over CDP (:9223)
        ├─ Launch(...).run()        tap through setup and start the protocol
        ├─ wait_for_run_outcome()   completed | error | recovery
        ├─ summary or Jira agent    completed: summary report; error: file a Jira bug
        └─ reset()                  back to the dashboard, then the other protocol
```

1. `main.py` loads `protocol_runs.<robot>` and calls its `run()`, which calls
   `utils.soak.soak` with the robot's forward/reverse `Launch` pair.
2. `connect` attaches Playwright to the Flex's existing Chromium on port
   `9223` and opens the protocols list.
3. `Launch` finds the protocol row by name and Date Added, then walks the
   setup screens and starts the run. A control that never appears gets two
   screen agents, then the driver stops with `StepError`.
4. `wait_for_run_outcome` waits until the ODD shows a run summary
   (`Run completed`, `Run failed`, `Run canceled`, including the warning
   variants) or `Launch recovery mode`.
5. Completed: the summary agent writes a report in the background. Error: the
   Jira agent bundles the latest run's logs and opens a bug. Recovery: the run
   is ticketed, then the driver stops with `RecoveryPause` and leaves the run
   paused for a person.
6. `reset` gets the display back to the dashboard (dashboard agents, at most
   ten, then `DashboardError`), and the loop starts the other protocol.

`utils/checkpoint.py` saves the leg and phase to `<state>/drivers/<ip>.json`;
`resume` continues from there. `12/7` stops before a protocol whose median past
duration would overrun twelve hours.

For the runner, the orchestrator, and the agents, read
[`ENGINEERING_HANDOFF.md`](ENGINEERING_HANDOFF.md).

## Running a robot

```bash
make setup
cp example.env .env
```

`make setup` installs both sides. `make setup-backend` creates `.venv` with uv,
runs `source .venv/bin/activate`, and installs the Python dependencies and
Playwright Chromium. The backend needs [uv](https://docs.astral.sh/uv/getting-started/installation/).
`make setup-frontend` installs the web app in `web/`. It needs Node 22; if the
system Node is older, make downloads 22 into `.node/` and uses that.

Start the lab UI with `make app`. On a dev machine that installs both sides if
needed, then runs the backend and the frontend together; Ctrl-C stops both
(`make dev` does the same anywhere). On a host where systemd runs
`abr-orchestrator.service` (the Pi), `make app` instead builds `web/dist` and
restarts that service, which serves the UI on port 8765. `abr-runner` restarts
too only with `make app RUNNER=1`, because a restart stops the drivers it
supervises. Pull first; `make app` does not fetch code. `make backend` alone
activates `.venv` and runs `python -m abr_orchestrator serve` on port 8765.
`make frontend` alone runs `npm run dev --prefix web`, which serves the app at
http://127.0.0.1:5173 and proxies `/api` to that backend. The server starts
without API keys. Chat returns `503 model is not configured` until
`OPENAI_API_KEY` is set.

The UI asks you to log in. Anyone who can reach it can create an account with a
username and password; new accounts get the role in `ABR_DEFAULT_ROLE`
(default `operator`). There is no email reset: on the server,
`python -m abr_orchestrator reset-password <username>` sets a new password and
logs that user out everywhere.

While that server is up it also watches every IP on the fleet page. During a
run, ffmpeg keeps a short buffer of the robot's camera (`:31950/hls/stream.m3u8`).
An error saves the last two minutes as an mp4 in this repo's `abr_videos/`
folder and pulls that robot's logs. The robots are the fleet IPs in
`abr_runner/runner.py`. If a robot's camera or live video is off, the log says
so and no clip is saved. Set `ABR_VIDEO_MONITOR=0` to turn this off. `make monitor`
runs the same watcher without the web server; leave it off when the server is
already recording.

Make's shell exits when setup finishes, so turn the virtualenv on in your own
terminal before the commands below:

```bash
source .venv/bin/activate
```

Fill in `.env`. `example.env` lists each variable. The Release-change agent and
the project `.cursor/mcp.json` read `GITHUB_PERSONAL_ACCESS_TOKEN` from the
environment.

The ODD must be reachable on port `9223` (CDP). Log collection also uses the
robot HTTP API on `31950`, and SSH as `root@<robot-ip>` for the Weston journal.

To watch or tap a robot's touchscreen yourself, click the robot on the Fleet
page and choose **Open screen**, or pick it from **Touchscreens** on the side
panel's new-tab screen. The panel
streams the screen over CDP on `9223` and sends your clicks back as taps.
Managers watch only; when a driver is running the screen starts view only until
you take control. The toolbar can also open Chrome DevTools served by the robot,
like the [devtool-helper](https://github.com/Opentrons/devtool-helper) extension.

**Terminal** on the same new-tab screen (or **Open terminal** on the robot's
card) opens a shell on the robot as `root@<robot-ip>`. The server runs the
system `ssh` with the same lab key and `~/.ssh/config` as the rest of the app,
so a robot that refuses the key shows `Permission denied (publickey)` in the
tab. You can open several terminals per robot. Switching tabs keeps each shell
running; closing a tab or reloading the page ends it.

Start the loop for a robot that already has a driver:

```bash
python3 main.py abr5
```

Stop it with Ctrl-C. `python3 main.py abr5 24/7 resume` picks up where the
last driver stopped, including waiting on a run that is still on the robot.
A fresh start resets the display first; a modal it cannot clear stops the
driver with `DashboardError`.

Collect logs without starting the loop:

```bash
python3 logs/robot_logs.py <robot-ip> <storage-directory>
```

## Automations

The **Automations** tab starts drivers for you. An automation picks one or
more robots, the same shift and start options as **Start driver**, and either
or both of:

- **Schedule**: a cron line (`minute hour day month weekday`) in lab time. At
  each match the runner queues every picked robot's driver. A robot whose
  driver is already queued or running is skipped.
- **New release**: the runner checks
  [Opentrons releases](https://github.com/Opentrons/opentrons/releases) every
  10 minutes. When a newer Flex release (`v*` with an `ot3-system` zip)
  appears, the robots you chose for it queue a driver that first installs that
  zip through the robot's update server, waits for the robot to come back on
  that version, then starts the loop. A robot already on that version or newer
  is not updated. The first release the runner sees is only recorded, so
  turning this on does not update anything until Opentrons publishes the next
  one. Set `GITHUB_PERSONAL_ACCESS_TOKEN` to avoid GitHub's anonymous rate
  limit.

**Runtime parameters** lists the values of each robot's forward and reverse
protocol, read from the robot's latest analysis of that upload. Only values
you change are saved. When a driver runs with changed values, it taps the
protocol row as usual, then creates the run over the robot HTTP API with those
values and the CSV file the protocol last used, instead of tapping through the
parameter screens. Unchanged protocols go through the ODD as before.

Automations run in `abr-runner` (or the embedded runner), so the runner must
be up for schedules and releases to fire. **Run now** queues the drivers
immediately.

## Docker

```bash
docker compose up --build
```

The UI is at http://127.0.0.1:8765. `.env` is read at runtime and is not copied into the image. Driver state, logs, summaries, and workspaces stay in Docker volumes. Mount the lab SSH key at `/home/abr/.ssh` when you need the Weston journal.

## Adding or changing a robot

Each file in `protocol_runs/` is one robot. Copy an existing driver and set:

- `ROBOT_IP` — the address this driver connects to. Add the driver to
  `CATALOG` in `abr_runner/runner.py` too; `tests/test_drivers.py` checks they
  match.
- `START_PROTOCOL` / `REVERSE_PROTOCOL` — the names shown on the protocols
  list. Both protocols must already be uploaded to the robot.
- The date string passed to `Launch` — must appear in that row's Date Added
  cell, so the driver selects the right upload when names repeat.

`Launch` options match how that protocol's setup screens behave:

| Argument | Default | What it does |
|---|---|---|
| `confirm_values` | `True` | Tap **Confirm values** during setup |
| `apply_offsets` | `True` | Open **Labware Offsets** and tap **Apply offsets** |
| `proceed_to_run` | `True` | Tap **Proceed to run** after **Start run** |
| `setup_steps` | `[]` | Extra taps after **Start setup** (CSV pickers, back buttons, and other locators) |

`abr1` and `abr2` use `setup_steps` to pick a CSV. Protocols that skip
confirm, offsets, or the proceed screen set the matching flag to `False`.

## Repo layout

| Path | Purpose |
|---|---|
| `main.py` | `python3 main.py <robot>` loads `protocol_runs.<robot>` and runs it |
| `protocol_runs/` | One driver per robot: IP, protocol names, upload dates, setup flags |
| `utils/soak.py` | The forward/reverse loop every driver runs |
| `utils/checkpoint.py` | Where a driver is, so it can resume |
| `utils/launch.py` | `Launch` — select a protocol and start the run |
| `utils/update.py` | Download a Flex release and install it on a robot |
| `utils/page.py` | ODD helpers: `connect`, `tap`, `protocol_row`, `wait_for_run_outcome`, `reset` |
| `agent/` | Sandboxed specialist agents (summary, Jira, error, dashboard, screen, driver, general) |
| `abr_runner/` | Starts and supervises driver processes; the SQLite registry; automations (`automations.py`) |
| `abr_orchestrator/` | Chat agent and web API over the runner and registry |
| `logs/` | Pull robot logs, the recovery image, and protocol intent. `artifact_cache.py` reuses artifacts for the same run |
| `ticketing/` | Create a Jira bug and attach files |
| `database/` | SQLite history for agent chats |
| `sandbox/skills/` | Instructions the agents open while triaging logs, filing Jira, or driving the ODD |
| `web/src/locales/` | Interface strings. See [`how_to_update_translations.md`](how_to_update_translations.md) |
