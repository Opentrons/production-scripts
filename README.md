# ai-abr

Automated run-and-recovery harness for an Opentrons Flex robot. A driver script
cycles a robot through protocols over its on-device display (ODD), and any time
a run ends in an error, a sandboxed AI agent is spun up to pull the robot's
logs, diagnose the failure, and perform recovery directly on the touchscreen.

## How it works

1. **Drive the robot** (`test.py`) — connects to the Flex's ODD over Chrome
   DevTools Protocol (CDP) with Playwright, starts a protocol, waits for it to
   finish, and resets for the next run. It alternates between a "fill" and a
   "reverse/empty" protocol in a loop.
2. **Detect failure** — after each run, `test.py` checks whether the ODD is
   showing "Run completed" or "Launch recovery mode" (i.e. an error).
3. **Collect logs** (`robot_logs.py`) — on error, pulls `api.log`,
   `server.log`, `serial.log`, `touchscreen.log`, the weston journal (SSH),
   the ODD console (CDP), calibration/instrument/module data, `VERSION.json`,
   and the latest run log, then zips them into `agent/logs/latest/`. The
   harness also downloads the onboard error-recovery camera still as
   `agent/error.jpg` when available.
4. **Diagnose and recover** (`main.py` + `agent_setup.py`) — starts a local
   sandbox (via the OpenAI Agents SDK), attaches Playwright to the same robot
   over CDP inside the sandbox, and runs an "Error agent" that:
   - triages the collected logs **and** `error.jpg` to find the error
     kind/code, physical deck evidence, and supporting lines, without dumping
     multi-MB log files into context, then
   - performs the necessary taps/confirms/retries on the ODD to recover the
     run (and opens Flex protocol skills when the fix is a protocol/deck
     change), using a library of skills (below) for both steps.

```
test.py  ──runs protocol──▶  Flex ODD (CDP)
   │
   └─ on error ─▶ robot_logs.py ──▶ agent/logs/latest/*.zip
                                        │
                                        ▼
                              main.py + agent_setup.py
                              (sandboxed AI agent)
                                        │
                          agent/skills/  (skill-context → robot-log-triage
                                          → playwright-cli / opentrons-odd)
                                        │
                                        ▼
                              taps/confirms on the Flex ODD
```

## Repo layout

| Path | Purpose |
|---|---|
| `test.py` | Playwright/CDP driver: connects to the robot's ODD, starts/resets protocols, detects run outcome (`completed` / `error`) |
| `robot_logs.py` | Standalone log collector (HTTP, SSH, CDP) — bundles a robot's logs into a single zip |
| `agent_setup.py` | Builds the sandbox manifest and the `SandboxAgent` ("Error agent") with its instructions and capabilities |
| `main.py` | Entry point — orchestrates the run loop, log collection on error, and the sandboxed agent invocation |
| `db.py` | Placeholder for persistence (currently unused) |
| `agent/skills/` | Skill library the agent draws on (see below); mounted into the sandbox as `agent/.agents/` |
| `agent/logs/latest/` | Most recently collected log bundle (gitignored) |

### Skills (`agent/skills/`)

Progressive-disclosure skills the sandboxed agent opens on demand, routed
through a single entry point:

- **`skill-context`** — first-layer router; always opened first to decide
  which other skills apply.
- **`robot-log-triage`** — diagnosis only for UI taps: locate the failing
  command, error kind/code, timestamp, and physical evidence from the log
  bundle plus `error.jpg` without loading full logs. Hands off to Flex
  skills when remediation is a protocol/deck change.
- **`playwright-cli`** — required for any on-screen action (tap, confirm,
  navigate, retry).
- **`opentrons-odd`** — ODD screen-map and tap conventions, used alongside
  `playwright-cli` when driving the touchscreen.
- **`opentrons-flex-skills/`** — a nested catalog of skills for *authoring*
  Flex Python Protocol API protocols (deck conventions, liquid handling, tip
  management, modules, gripper moves, simulation/analysis gate). Open when
  triage concludes the fix is a protocol edit.

`agent/.agents/` is the sandbox-mounted copy of `agent/skills/` produced when
the agent runs; treat `agent/skills/` as the source of truth when editing
skills.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
```

Create a `.env` file with:

```
OPENAI_API_KEY=...
OPENAI_BASE_URL=...   # optional, if routing through a custom endpoint
```

In `test.py`, set `ROBOT_IP` to your Flex's IP address (the ODD must be
reachable on port `9223` for CDP, and `31950` for the HTTP API) and update
`START_PROTOCOL` / `REVERSE_PROTOCOL` (and their "Date Added" match strings)
to match protocols already uploaded to the robot.

SSH access (`root@<robot-ip>`) is used by `robot_logs.py` to pull the weston
journal — make sure key-based SSH to the robot works if you want that log.

## Usage

Run the full loop (drive protocols, collect logs and invoke the agent on
error):

```bash
python3 main.py
```

Collect a robot's logs on their own, without running the agent:

```bash
python3 robot_logs.py <robot-ip> <storage-directory>
```
