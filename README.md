# ai-abr

Automated run-and-recovery harness for an Opentrons Flex robot. A per-robot
driver cycles the Flex through protocols over its on-device display (ODD), and
any time a run ends in an error, a sandboxed AI agent is spun up to pull the
robot's logs, diagnose the failure, and perform recovery directly on the
touchscreen.

## How it works

1. **Drive the robot** (`protocol_runs/<robot>.py`) — connects to the Flex's
   ODD over Chrome DevTools Protocol (CDP) with Playwright, starts a protocol,
   waits for it to finish, and resets for the next run. It alternates between a
   "fill" and a "reverse/empty" protocol in a loop. `main.py` selects which
   robot module to load (`python3 main.py abr4`).
2. **Detect failure** — after each run, the driver checks whether the ODD is
   showing "Run completed" or "Launch recovery mode" (i.e. an error).
3. **Collect logs** (`logs/`) — on error, pulls `api.log`, `server.log`,
   `serial.log`, `touchscreen.log`, the weston journal (SSH), the ODD console
   (CDP), calibration/instrument/module data, `VERSION.json`, and the latest
   run log, then zips them into `sandbox/logs/latest/`. Also downloads the
   onboard error-recovery camera still as `sandbox/error.jpg` when available,
   and writes `sandbox/protocol_intent.json` from the robot's analysis of the
   protocol that just ran.
4. **Diagnose** (`agent/`) — starts a local sandbox (via the OpenAI Agents
   SDK) and runs an "Error agent" that triages logs, `error.jpg`, and
   protocol intent to find the root cause and recommended fix. Chat history is
   stored in `database/`. (**Protocol agent temporarily disabled** — when
   re-enabled, protocol-change fixes hand off to the **Protocol agent** tool,
   which uses Flex protocol skills to write or modify the protocol.)

```
main.py <robot>
   │
   └─▶ protocol_runs/<robot>.py  ──runs protocol──▶  Flex ODD (CDP)
              │
              └─ on error ─▶ logs/ ──▶ sandbox/logs/latest/*.zip
                                           │
                                           ▼
                                 agent/ (agent_runner + agent_setup)
                                 (sandboxed AI agent)
                                           │
                                 sandbox/skills/  (skill-context → robot-log-triage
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
| `main.py` | CLI entry — `python3 main.py <robot>` loads `protocol_runs.<robot>` |
| `robots.py` | Name → IP map for known ABR robots |
| `protocol_runs/` | Per-robot Playwright/CDP drivers (`abr4.py`, `abr6.py`, …): start/reset protocols, detect run outcome |
| `agent/` | Sandboxed agent package |
| `agent/agent_runner.py` | Invokes summary/error agents (sandbox session, CDP attach, streaming) |
| `agent/agent_setup.py` | Builds the sandbox manifest and `SandboxAgent`s (Error / Summary; Protocol agent temporarily disabled) |
| `agent/build_prompts.py` | System/user prompts and chat-history wiring |
| `logs/` | Robot log collection helpers |
| `logs/robot_logs.py` | Standalone collector (HTTP, SSH, CDP) — bundles a robot's logs into a single zip |
| `logs/log.py` | Pulls logs, `error.jpg`, and `protocol_intent.json` into `sandbox/` for the agent |
| `logs/analysis.py` | Protocol Analysis API client (used when Protocol agent is re-enabled) |
| `database/` | SQLite chat persistence (`chats.db`) for agent conversations |
| `sandbox/` | Host root mounted into the sandbox |
| `sandbox/skills/` | Skill library the agent draws on (see below); source of truth when editing skills |
| `sandbox/.agents/` | Sandbox-mounted copy of `sandbox/skills/` produced when the agent runs (gitignored) |
| `sandbox/logs/latest/` | Most recently collected log bundle |

### Skills (`sandbox/skills/`)

Progressive-disclosure skills the sandboxed agent opens on demand, routed
through a single entry point:

- **`skill-context`** — first-layer router; always opened first to decide
  which other skills apply.
- **`robot-log-triage`** — root-cause diagnosis from the log bundle, `error.jpg`,
  and protocol intent without loading full logs; fills an intended/claimed/observed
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
- **`jira-mcp-skills/`** — nested catalog for the Atlassian Rovo MCP
  (`plugin-atlassian-atlassian`): auth/`cloudId`, search/JQL, project metadata,
  and issue create/edit/comment/transition. Open `jira-mcp-usage` first.

`sandbox/.agents/` is the sandbox-mounted copy of `sandbox/skills/`; treat
`sandbox/skills/` as the source of truth when editing skills.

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

In `robots.py`, confirm the robot name maps to the correct IP. In the matching
`protocol_runs/<robot>.py`, set `ROBOT_IP` (the ODD must be reachable on port
`9223` for CDP, and `31950` for the HTTP API) and update `START_PROTOCOL` /
`REVERSE_PROTOCOL` (and their "Date Added" match strings) to match protocols
already uploaded to the robot.

SSH access (`root@<robot-ip>`) is used by `logs/robot_logs.py` to pull the
weston journal — make sure key-based SSH to the robot works if you want that
log.

## Usage

Run a robot's protocol loop via the CLI entry (loads `protocol_runs.<robot>`):

```bash
python3 main.py abr4
```

Or run a driver directly:

```bash
python3 protocol_runs/abr4.py
```

Collect a robot's logs on their own, without running the agent:

```bash
python3 logs/robot_logs.py <robot-ip> <storage-directory>
```
