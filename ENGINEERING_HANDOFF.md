# AI-ABR Engineering Handoff

## Project purpose

AI-ABR is an automation and recovery harness for Opentrons Flex assay
development robots (ABRs). It repeatedly runs a forward protocol and a
reverse/reset protocol through the robot's on-device display (ODD), captures
run evidence, and makes that evidence available to sandboxed AI agents for
reporting, failure diagnosis, and Jira filing.

The core engineering problem is broader than browser automation: the system
must coordinate a physical robot, an asynchronous touchscreen UI, several
robot APIs, large diagnostic artifacts, and an AI workflow without confusing
artifacts from different runs.

## Current system at a glance

```text
main.py <robot>
  -> dynamically imports protocol_runs/<robot>.py
  -> Playwright connects to the Flex ODD over CDP (:9223)
  -> driver selects and runs forward/reverse protocols
  -> driver classifies the ODD result
       -> completed: optional Summary agent
       -> error: optional Jira/Error agent
  -> artifact cache resolves the robot's latest run ID
  -> collectors fetch logs, run metadata, protocol intent, and optional image
  -> sandboxed agent reads artifacts and task-specific skills
  -> output is streamed, persisted when applicable, or sent to Jira
```

The repository currently mixes production paths with robot-specific
experimental paths. Agent invocation is active in `protocol_runs/abr14.py`,
commented out for ABR7 and DVT10, and replaced by a manual continue prompt in
several other drivers. A new agent should inspect the selected robot driver
before assuming the full workflow runs automatically.

## Technologies and why they are used

- **Python 3 and `asyncio`** coordinate long-running robot runs, browser waits,
  and streamed agent execution.
- **Playwright** attaches to the existing Chromium instance on the ODD through
  Chrome DevTools Protocol. It locates protocols, advances setup screens,
  starts runs, detects completion/recovery screens, and returns to the
  dashboard.
- **Opentrons robot HTTP API** on port `31950` supplies health, runs, commands,
  protocols, analyses, instruments, modules, calibration, logs, and recovery
  images.
- **CDP and `websocket-client`** capture the ODD browser console. CDP is also
  exposed to an agent session when UI recovery is enabled.
- **SSH/SCP** retrieve the Weston journal and `/etc/VERSION.json`, which are
  not collected through the robot HTTP API.
- **OpenAI Agents SDK** creates streamed `SandboxAgent` workflows. The current
  code uses local Unix sandboxes with explicit filesystem, shell, skills,
  environment, and certificate grants.
- **Progressive-disclosure agent skills** in `sandbox/skills/` provide
  specialized instructions for log triage, ODD interaction, HTTP fixits,
  Flex protocol review, Jira, and (currently disabled) protocol repair.
- **SQLite** stores chats and messages in `<ABR_STATE_DIR>/orchestrator.db`, allowing an
  error-analysis conversation to be resumed by chat ID.
- **Jira REST APIs** create RQA Bug issues under epic `RQA-6052` and attach
  run artifacts.
- **`requests`, JSON, CSV, and ZIP tooling** implement API integration and
  artifact packaging.
- **Environment variables** provide OpenAI and Jira credentials. Robot
  addresses and protocol names are currently code configuration.

## Major components

### Robot orchestration

`main.py` accepts a robot name and imports the matching module from
`protocol_runs/`. Each driver contains the robot IP, protocol display names,
upload dates, and the ODD navigation sequence for that robot.

The drivers alternate between:

1. Selecting the forward protocol.
2. Completing setup and starting the run.
3. Waiting indefinitely, or for a driver-specific timeout, for a completed,
   failed, canceled, or recovery screen.
4. Handling or reporting the outcome.
5. Returning to the protocol list.
6. Running the reverse/reset protocol and repeating.

The UI waits and dashboard reset sequence are important engineering details:
the ODD performs asynchronous navigation after a run is dismissed, so the
driver waits for the dashboard before changing the hash route to protocols.

### Artifact collection

`logs/robot_logs.py` gathers a cross-layer diagnostic bundle:

- `api.log`, `server.log`, `serial.log`, and `touchscreen.log`
- Weston journal
- ODD console events
- robot health and software version
- calibration, instruments, and modules
- latest run metadata and paginated commands

It writes a ZIP, while `logs/log.py` extracts the latest bundle to
`sandbox/logs/latest/`. The same module downloads the run's recovery image to
`sandbox/error.jpg` and creates `sandbox/protocol_intent.json` from the
robot-side protocol analysis. Protocol intent deliberately records resolved
`load*` and `configureNozzleLayout` commands so diagnosis uses what the robot
actually ran rather than trusting a possibly stale local protocol file.

### Run-scoped artifact cache

The latest branch work adds `logs/artifact_cache.py`. All three agent entry
points now call `ensure_artifacts()` instead of independently downloading the
same evidence.

The cache:

1. Requests the robot's latest run ID.
2. Reuses a process-local `RunArtifacts` entry when that run ID is already
   cached.
3. On a miss, refreshes logs and protocol intent.
4. Downloads `error.jpg` only when the caller requests an image.
5. Can invalidate one run or the complete in-memory cache.

This prevents Summary, Error, and Jira agents invoked for the same run from
repeating expensive log collection. The cache is intentionally in memory: it
does not survive a process restart and does not validate every cached file on
a hit. The image is the only artifact repaired lazily when missing.

### Agent runtime

`agent/agent_setup.py` builds local sandbox manifests and agents. The sandbox
root is `sandbox/`, with temporary Playwright state kept inside that tree to
remain compatible with OS sandbox restrictions. Certificate directories are
granted read-only for outbound HTTPS.

There are three designed workflows:

- **Summary agent:** read-only post-run report that writes
  `sandbox/run_summary.md`.
- **Error agent:** evidence-based root-cause diagnosis with optional HTTP
  fixit guidance. Protocol editing and direct ODD action are currently
  disabled by its system prompt.
- **Jira agent:** factual, non-diagnostic Bug creation with relevant
  attachments.

Prompts in `agent/build_prompts.py` enforce artifact identity checks,
bounded log reads, evidence hierarchy, deck-map reconciliation, and strict
separation between diagnosis, reporting, repair, and ticket creation.

### Persistence and ticketing

`database/` creates a lightweight SQLite schema for chats and ordered
messages. `ticketing/jira.py` exposes two agent tools: create a Bug and attach
a sandbox file. Jira authentication expects `JIRA_EMAIL` and
`JIRA_API_TOKEN`.

## Engineering work required to build the project

The project required the following engineering tracks:

1. **Robot connectivity and configuration**
   - Map robot names to network addresses.
   - Validate access to HTTP `31950`, CDP `9223`, and SSH.
   - Match each driver to protocol names and upload dates on its robot.

2. **Reliable ODD automation**
   - Attach to the robot's existing browser rather than launch a new one.
   - Build reusable tap, route, protocol-row, result-detection, and reset
     primitives.
   - Handle long physical runs and delayed UI transitions without fixed
     run-duration assumptions.

3. **Run outcome classification**
   - Recognize completed-with-warnings, failure, cancellation, and recovery
     screens.
   - Preserve manual fallback behavior where autonomous handling is not
     enabled.

4. **Multi-source observability**
   - Combine API, serial, server, touchscreen, browser-console, Weston,
     calibration, hardware, and run-command evidence.
   - Paginate command retrieval and package artifacts consistently.
   - Avoid feeding multi-megabyte raw logs directly into model context.

5. **Artifact provenance**
   - Capture the robot-side protocol analysis and run ID.
   - Treat local protocol files and recovery images as potentially stale.
   - Add run-ID caching so multiple downstream workflows share one snapshot.

6. **Agent safety and specialization**
   - Isolate agent execution in a constrained local sandbox.
   - Route work through task-specific skills.
   - Separate read-only summaries, diagnosis, protocol repair, UI recovery,
     HTTP fixits, and Jira filing to prevent unintended robot changes.

7. **Operational outputs**
   - Stream agent progress to the host.
   - Persist conversations for follow-up analysis.
   - Track token cost.
   - Generate a run summary or create a Jira Bug with evidence attached.

## Latest branch changes

The current `main` branch includes the artifact-cache work merged from
`implement-caching`, followed by an ABR7-specific change:

- Added `logs/artifact_cache.py` with run-ID-based artifact reuse and explicit
  invalidation.
- Routed Summary, Error, and Jira agents through `ensure_artifacts()`.
- Made image collection caller-dependent (`need_image=True` for Summary and
  Error, `False` for Jira).
- Added `log_test.py` as a minimal manual log-collection script for ABR7.
- Disabled ABR7's automatic Summary/Jira invocation by commenting out the
  calls in `wait_for_run_complete()`.
- Refreshed the checked-in sample artifacts under `sandbox/logs/latest/`.

The refreshed logs are captured runtime data, not application logic.

## Setup and operation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
```

Required or relevant environment:

```text
OPENAI_API_KEY=...
OPENAI_BASE_URL=...       # optional
JIRA_EMAIL=...            # required for Jira workflow
JIRA_API_TOKEN=...        # required for Jira workflow
```

Before a run:

1. Confirm the target robot IP and network reachability.
2. Confirm protocol names and "Date Added" values in its driver.
3. Confirm key-based SSH if Weston and version collection are required.
4. Review that driver's `wait_for_run_complete()` behavior.
5. Start with `python3 main.py <robot>`.

## Current limitations and handoff warnings

- There is no automated test suite or CI configuration in the repository.
  Validation currently depends on a reachable physical robot and manual
  scripts.
- Robot drivers duplicate substantial navigation logic and contain
  robot-specific constants, so fixes can drift between robots.
- Agent behavior is not uniformly enabled across drivers. ABR7 currently
  continues without invoking Summary or Jira agents.
- The protocol-repair agent and its analysis gate are intentionally commented
  out. Do not describe protocol rewriting as an active capability.
- `agent/agent_runner.py` currently calls `agent_setup.build_agent()`, while
  the setup module exposes `build_error_agent()`. It also calls an unqualified
  `add_message()` when saving Error-agent output. These paths need correction
  before treating Error-agent execution as production-ready.
- The artifact cache is process-local and keyed only by run ID. It assumes the
  latest run returned by `/runs?pageLength=1` is the same run selected by the
  collector.
- `logs/robot_logs.py` selects `run_list[-1]`, while the cache and other
  collectors use the first item returned with `pageLength=1`. API ordering
  should be verified so a bundle cannot mix run identities.
- Several HTTP requests do not consistently set timeouts or call
  `raise_for_status()`. A disconnected robot can therefore fail late or
  produce partial artifacts.
- `sandbox/logs/latest/`, `error.jpg`, protocol intent, and SQLite data are
  mutable runtime state. They should not be assumed current without matching
  run IDs and timestamps.

## Recommended starting point for another agent

1. Read this file and `README.md`.
2. Inspect the selected `protocol_runs/<robot>.py`; behavior differs by robot.
3. Trace agent calls through `agent/agent_runner.py`, then read the relevant
   system prompt in `agent/build_prompts.py`.
4. Treat `sandbox/skills/skill-context/SKILL.md` as the skill entry point.
5. Establish run identity before using anything in `sandbox/logs/latest/`.
6. Preserve the separation between observation, diagnosis, ticketing, and
   robot mutation.
7. For code changes, prioritize tests around artifact identity/caching and a
   shared driver abstraction before expanding autonomous recovery.
