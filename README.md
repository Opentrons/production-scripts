# ai-abr

24/7 runner for Opentrons Flex assay robots (ABRs). A driver attaches to a
robot's on-device display, starts a protocol, waits for it to finish, then
starts the matching reverse/reset protocol and repeats. If a run errors, a
sandboxed agent pulls the robot's logs and files a Jira bug before the loop
continues.

## How a 24/7 run works

```
python3 main.py <robot>
        │
        ▼
protocol_runs/<robot>.py
        │
        ├─ connect(ip)              attach to the ODD over CDP (:9223)
        ├─ Launch(...).run()        tap through setup and start the protocol
        ├─ wait_for_run_outcome()   block until the run finishes or errors
        ├─ jira_agent(ip)           on error: collect logs and file a Jira bug
        └─ reset()                  return to the protocol list and repeat
```

1. `main.py` loads `protocol_runs.<robot>` and calls its `run()`.
2. `connect` attaches Playwright to the Flex's existing Chromium on port
   `9223` and opens the protocols list.
3. `Launch` finds the protocol row by name and Date Added, then walks the
   setup screens and starts the run.
4. `wait_for_run_outcome` waits until the ODD shows a run summary
   (`Run completed`, `Run failed`, `Run canceled`, including the warning
   variants) or `Launch recovery mode`. It returns `"completed"` or `"error"`.
5. On `"error"`, the driver calls `jira_agent`, which bundles the latest run's
   logs and opens a Jira bug.
6. `reset` returns to the dashboard, then back to the protocols list, and the
   loop starts the other protocol.

The standard loop alternates a forward protocol and a reverse protocol forever:

```python
async with connect(ROBOT_IP) as page:
    start = Launch(page, START_PROTOCOL, "9/21/26")
    reverse = Launch(page, REVERSE_PROTOCOL, "9/21/26")
    while True:
        for launch in (start, reverse):
            await launch.run()
            if await wait_for_run_outcome(page) == "error":
                await agent_runner.jira_agent(ROBOT_IP)
            await reset(page)
```

`abr9` stops the process after an error instead of continuing. `abr10` and
`abr14` ask on stdin before continuing. `abr14` also writes a run summary
after every run, and it starts by waiting for a run that is already in
progress.

## Running a robot

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
```

Create a `.env` with:

```
OPENAI_API_KEY=...
OPENAI_BASE_URL=...    # optional
JIRA_EMAIL=...         # required for the error ticket
JIRA_API_TOKEN=...     # required for the error ticket
```

The ODD must be reachable on port `9223` (CDP). Log collection also uses the
robot HTTP API on `31950`, and SSH as `root@<robot-ip>` for the Weston journal.

Start the loop for a robot that already has a driver:

```bash
python3 main.py abr5
```

That is the same as `python3 -m protocol_runs.abr5`. Stop it with Ctrl-C.
Leave the robot's touchscreen on the protocols list before starting; `connect`
routes there, but a modal or an in-progress run will block the first launch.
`abr14` is the exception: it expects a run to already be underway.

Collect logs without starting the loop:

```bash
python3 logs/robot_logs.py <robot-ip> <storage-directory>
```

## Adding or changing a robot

Each file in `protocol_runs/` is one robot. Copy an existing driver and set:

- `ROBOT_IP` — the address this driver connects to. `robots.py` is only a
  name-to-IP reference; the driver does not read it.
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

`wait_for_run_outcome` waits indefinitely (`timeout=0`). Pass a millisecond
timeout when a robot should give up if the summary never appears.

## Repo layout

| Path | Purpose |
|---|---|
| `main.py` | `python3 main.py <robot>` loads `protocol_runs.<robot>` and runs it |
| `protocol_runs/` | One 24/7 driver per robot |
| `utils/launch.py` | `Launch` — select a protocol and start the run |
| `utils/page.py` | ODD helpers: `connect`, `tap`, `protocol_row`, `wait_for_run_outcome`, `reset` |
| `robots.py` | Name → IP reference. Drivers use their own `ROBOT_IP` |
| `agent/` | Sandboxed agents. The 24/7 loop calls `jira_agent`; `summary_agent`, `error_agent`, and `general_agent` are available for other workflows |
| `logs/` | Pull robot logs, the recovery image, and protocol intent. `artifact_cache.py` reuses artifacts for the same run |
| `ticketing/` | Create a Jira bug and attach files |
| `database/` | SQLite history for agent chats |
| `sandbox/skills/` | Instructions the agents open while triaging logs, filing Jira, or driving the ODD |
