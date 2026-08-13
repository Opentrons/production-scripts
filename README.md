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
   `agent/error.jpg` when available. Place the failing protocol source in
   `agent/` manually for now (prefer `agent/protocol.py`).
4. **Diagnose** (`main.py` + `agent_setup.py`) — starts a local sandbox (via
   the OpenAI Agents SDK) and runs an "Error agent" that triages logs,
   `error.jpg`, and the provided protocol to find the root cause and
   recommended fix. (**Protocol agent temporarily disabled** — when re-enabled,
   protocol-change fixes hand off to the **Protocol agent** tool, which uses
   Flex protocol skills to write or modify the protocol.)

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
                                          → [protocol-agent TEMPORARILY DISABLED]
                                          → opentrons-flex-skills for review;
                                          error-recovery-fixit for HTTP fixits;
                                          playwright-cli when UI action needed)
                                        │
                                        ▼
                              root-cause diagnosis (+ optional ODD taps)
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
- **`robot-log-triage`** — root-cause diagnosis from the log bundle, `error.jpg`,
  and `protocol.py` without loading full logs; fills an intended/claimed/observed
  per-load map before Flex authoring. (**Protocol-agent handoff temporarily
  disabled** — describe needed protocol edits in Recommended fix only.)
- **`protocol-agent`** — **TEMPORARILY DISABLED.** When re-enabled: diagnosis
  says the Protocol API source must change → Error agent invokes the
  **Protocol agent** tool (do not rewrite `.py` yourself); Protocol agent uses
  `opentrons-flex-skills` to write/patch. Skip for setup-only or UI-only fixes.
- **`error-recovery-fixit`** — when a run is in `awaiting-recovery*` and
  recovery is via HTTP protocol-engine **fixit** commands (home, gripper/
  stacker recovery, resume/stop), not a protocol rewrite or ODD taps.
- **`playwright-cli`** — for on-screen action when explicitly required (tap,
  confirm, navigate, retry); not the default in root-cause mode.
- **`opentrons-odd`** — ODD screen-map and tap conventions, used alongside
  `playwright-cli` when driving the touchscreen.
- **`opentrons-flex-skills/`** — nested catalog for authoring *and* reviewing
  Flex Python Protocol API protocols (deck, liquid handling, tips, modules,
  gripper moves, simulation). Error agent opens these to *evaluate* API
  legality **after** the triage deck map; Protocol agent opens them to
  *write or modify* a protocol.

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
