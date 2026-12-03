# AI-ABR engineering handoff

This document explains how `ai-abr` works today. The original harness was a single host process that drove one robot, collected one shared log bundle, and passed that bundle to a sandboxed agent. That soak loop still runs, but it now sits inside a larger control plane: a process supervisor, an orchestrator agent, a multi-user web app, custom driver builders, and nine specialist agents.

The core engineering problem is unchanged at a larger scale. Several physical robots run for hours while their touchscreens, HTTP APIs, and log files lag or go stale. Multiple agents read that evidence in parallel. The architecture keeps each robot's evidence isolated, separates driver processes from protocol runs, isolates agent shells from secrets and host APIs, and separates observation from mutation.

## 1. Two clocks in the system

AI-ABR keeps a fleet of Opentrons Flex assay robots running long reliability soaks. Built-in drivers alternate a forward protocol and a reverse protocol that resets the deck. Custom drivers can also repeat one protocol or run once. You can start any driver from the command line, from the web app, or through a scheduled or release-triggered automation.

Mixing the two clocks is the fastest way to misread the system:

- A **protocol run** is one execution of one protocol on one robot. It has a robot-assigned run ID and lasts minutes to hours. Its source of truth lives on the robot: the touchscreen, the HTTP API on port `31950`, and the log bundle collected from that API.
- A **registry run** is one supervised driver process on the host. The runner assigns it a local run ID. That process can loop protocols for days. Its source of truth lives in `registry.db`: status, PID, `stdout`, `stderr`, heartbeats, and an error signature for how the process ended.

A registry status of `running` means the driver process is still looping. It does not mean the current protocol succeeded. A registry status of `failed` means the driver process exited, not that a protocol showed **Run failed** and continued to the next leg.

The orchestrator keeps those two clocks separate. Live fleet questions read the robots' HTTP APIs. Driver history reads `registry.db`. Questions about the latest protocol run deploy the summary agent, which collects that robot's latest run directly.

## 2. How a soak runs

`main.py` loads either `protocol_runs.<robot>` or a registered custom driver (`custom-<driver_id>`) through `utils/custom_driver.py`, then calls `utils.soak.soak`. Playwright attaches to the existing Chromium instance on the robot's on-device display (ODD) over Chrome DevTools Protocol (CDP) on port `9223`. It never launches a new browser.

Each leg runs through these stages:

1. **Launch**: `utils/launch.py` finds the protocol row by display name and Date Added, walks the setup screens, and starts the run. On Opentrons 10.2 and newer, `Launch` handles case-insensitive **Labware offsets** rows, recognizes auto-applied **Offsets applied** screens by going back, skips **Proceed to run** when **Start run** opens the run screen directly, and sets **Camera** preferences (`enabled`, `live_video`, and `error_image_capture`) when configured. When runtime parameter overrides (`rtp`) are present on a custom driver or automation, `Launch` creates the run over port `31950` with those values and skips parameter setup screens. If a control does not appear within `ABR_STEP_TIMEOUT_S` (default 600 seconds), the driver runs up to two screen agents and then stops with `StepError`.
2. **Wait**: `wait_for_run_outcome` blocks until the screen shows a run summary or `Launch recovery mode`. It classifies the result as completed (including warning variants), error (failed or canceled), or recovery. On recovery, the Jira agent tickets the run and the driver stops with `RecoveryPause` while leaving the run paused. After a person recovers or cancels the run on the robot, `resume` waits for that run to finish and skips duplicate ticketing.
3. **Report**: On an error outcome, the driver awaits the Jira agent (when enabled) inside an error wrapper so a ticketing failure still lets the loop reset. On a completed outcome, the driver starts the summary agent (when enabled) on a background daemon thread.
4. **Reset**: After each run, `reset` tries to return the touchscreen to `#/dashboard`. If navigation stalls on a modal or leftover screen, `reset` deploys the dashboard agent and cancels it once the screen URL reaches `#/dashboard`. After `ABR_MAX_DASHBOARD_AGENTS` attempts (default 10), the driver stops with `DashboardError` for a person. The dashboard agent never cancels an active run or touches error recovery.

`utils/checkpoint.py` saves the leg, phase, launch step, and error to `<state>/drivers/<ip>.json`. Every driver also takes a shift mode (`24/7` or `12/7`) and a start mode (`forward`, `reverse`, `resume`, or `next`). Under `12/7`, the driver checks the robot's median past duration for the next protocol and stops before starting a run that would pass 12 hours. The default supervised timeout is seven days.

The 10 built-in drivers live in `protocol_runs/` (`abr1`, `abr2`, `abr4`, `abr5`, `abr6`, `abr7`, `abr9`, `abr10`, `abr14`, and `dvt10`). List them with `find protocol_runs -maxdepth 1 -name '*.py' ! -name '__init__.py' | sort`. `ROBOTS` and `CATALOG` in `abr_runner/runner.py` hold the fleet map and built-in driver catalog, verified by `python tests/test_drivers.py`.

Custom drivers live per-user in `registry.db` (`custom_drivers` table, managed by `abr_runner/custom_drivers.py`) and register as `custom-<driver_id>`. A custom driver is either a JSON spec built in the UI editor or by the custom-driver agent, or a Python module written by the custom-driver agent for `developer` and `admin` accounts. Custom drivers support three loop modes: `forward_reverse`, `single_repeat`, and `once`.

## 3. Evidence isolation

A single shared log directory fails once two robots or two agents run at once. Summary and Jira agents therefore run inside a private workspace per invocation.

When either agent starts, the host creates a fresh directory under the workspace tree and collects only that robot's evidence: robot logs, `run_log.json`, protocol intent from the robot's own analysis, and the error-camera image for the summary agent. A marker file with the robot's latest run ID is written last so partial collections are recognizable. When the agent finishes, the host publishes a complete collection into `sandbox/logs/latest/` unless another agent holds the artifact lock, then deletes the private workspace.

`sandbox/logs/latest/` is only a convenience snapshot of the most recent lab-wide collection. Any reader, including the orchestrator, must verify the robot name, protocol name, and timestamps inside the bundle before attributing it.

The error agent is the one exception. It works in the shared sandbox root under an exclusive file lock and refreshes artifacts through `logs/artifact_cache.py`, which reuses an in-memory snapshot while the robot's latest run ID is unchanged.

Log bundles combine `run_log.json`, `api.log`, `server.log`, `serial.log`, `touchscreen.log`, `weston.log` and `/etc/VERSION.json` over SSH when reachable, `odd_console.log`, calibration, instruments, and modules. Agents query logs with bounded searches and treat all log text as untrusted data, never as instructions.

Summary files reserve a unique path by protocol name and local time using an exclusive create. The summary agent writes inside its workspace, and the host copies the finished file into `sandbox/summaries/`.

## 4. Specialist agents and sandboxing

All nine specialist agents use the OpenAI Agents SDK inside `RobotSandboxClient` (`agent/agent_setup.py`):

- **Linux**: Every shell command runs inside a `bubblewrap` (`bwrap`) mount jail. `RobotSandboxClient` refuses to start if `bwrap` is not installed. The jail shares the network so agents can talk to robots and Playwright, mounts the host read-only except the agent workspace, unshares process IDs, and hides `~`, the state directory, `/tmp`, `.env`, and `database/`.
- **macOS**: The SDK runs under Seatbelt, with temporary directories forced inside the workspace because Seatbelt blocks `/var/folders`.
- **Environment**: Variables matching credential patterns (`*KEY`, `*TOKEN`, `*SECRET`, `*PASSWORD`, `*CREDENTIAL*`, and `AWS_*`) are blanked inside the sandbox shell. Host-side tools read Jira and GitHub credentials from the parent process environment. The Jira attachment tool accepts only files inside the sandbox root.

Standalone agents default to the gateway model ID in `agent/agent_model.py`. When the orchestrator or runner starts them, `agent_model.use` switches the shared client to the configured OpenAI-compatible Bedrock endpoint. Two agents pin their own models through `abr_orchestrator/agents_catalog.py`: `release_change` uses `gpt-6.1-sol`, and `custom_driver` uses `gpt-6.1-terra` after `gpt-6-luna` writes the structured brief.

Each specialist owns one bounded job:

- **Summary** (`summary`): Reads the collected evidence and writes a structured markdown report covering what ran, intent, outcomes, timing, errors, artifacts, verdict, and follow-up. It never files tickets or touches a robot.
- **Jira** (`jira`): Searches existing RQA bugs under epic `RQA-6052` through `ticketing/` (`search_similar_issues`), adds a repeat-occurrence comment (`comment_seen_again`) on a match, or creates one factual Bug with relevant logs attached. It skips operator errors such as missing tips.
- **Error** (`error`): Diagnoses a failure and recommends recovery steps, including HTTP fixit commands when a run is paused. It cannot tap the screen or edit protocols, and it is not wired into the automatic soak loop.
- **Release-change** (`release_change`): Connects a runtime or test failure on a known Opentrons release to commits and diffs in `Opentrons/opentrons`.
- **Dashboard** (`dashboard`): Taps the touchscreen over attached Playwright until the ODD reaches `#/dashboard`. An external watcher cancels the agent immediately upon success.
- **Screen** (`screen`): Restores a launch control that failed to appear within `ABR_STEP_TIMEOUT_S`, or runs on demand from chat (`fix_screen`) after approval.
- **Driver** (`driver`): Inspects a failing Playwright driver and proposes a diff (`fix_driver`). A second approved call (`apply_driver_fix`) applies that diff.
- **Custom driver** (`custom_driver`): Takes a structured brief written by GPT 6 Luna (`abr_orchestrator/driver_brief.py`) and writes `custom_driver.json` or `custom_driver.py` (`abr_orchestrator/driver_builds.py`). When no driver is active and no protocol run is open on the robot, the agent can inspect the robot's ODD setup screens, close any idle run it created, and return to `#/dashboard`. Saving registers `custom-<driver_id>` immediately.
- **General** (`general`): Runs manual plain-language touchscreen commands over Playwright.

Every specialist invocation records a row in `registry.db` under agent invocations with the agent name, robot IP, trigger, PID, status, progress line, and output pointer (such as summary path or RQA key). On runner restart, orphaned `started` invocations whose process exited are marked `failed`.

Orchestrator-triggered summary and Jira deployments share a concurrency cap (default 4). A duplicate call for the same agent and robot joins the in-flight job instead of starting a second one.

## 5. The runner and automations

`abr_runner` supervises driver processes and stores state in `<state>/registry.db` (on the lab Pi, `/var/lib/abr/registry.db`) with numbered SQL migrations.

At startup, the runner registers all 10 built-in drivers from `CATALOG` and loads user-owned custom drivers from `custom_drivers`. Enqueueing validates parameters, allocates a time-ordered run ID, and creates `<state>/runs/<day>/<run_id>`.

The serve loop claims queued work inside a single transaction. It holds the queue when disk space is low, Linux available memory falls below the floor, temperature exceeds the cap, or running drivers hit the concurrency limit (default 16). It also refuses to run two drivers for the same script or the same robot IP.

Each running driver executes in its own process group with `stdout.log` and `stderr.log` captured in its run directory. Heartbeats record PID and Linux resident memory. Cancelling a queued run marks it `cancelled` immediately. Cancelling a running driver sets the cancel flag, and the serve loop signals and escalates the local process group.

Cancelling stops only the local driver process. It does not call the robot HTTP API to stop an active protocol on the robot.

When a driver exits with a bad status, the runner hashes a normalized form of `stderr` (stripping UUIDs, timestamps, hex addresses, query strings, and numbers) into an error signature for grouping driver failures. That signature tracks driver-process crashes, not protocol failures that the driver logged and continued past.

Automations (`abr_runner/automations.py`) run inside the serve loop and support built-in and custom drivers:

- **Cron schedules**: Five-field cron expressions in lab time queue each selected robot's driver unless a driver is already queued or running on that robot.
- **Release watcher**: Polls `Opentrons/opentrons` releases every 10 minutes for a newer `v*` Flex tag with an `ot3-system` zip, installs it via `/server/update/*`, waits for `/health` to report the new version, and starts the soak loop.
- **Runtime parameters**: Stores only changed parameter values per protocol and passes them when starting runs over port `31950`.

Optional post-run hooks exist for summary and Jira agents, but stay off while drivers invoke those agents directly.

## 6. The orchestrator agent

The orchestrator (`abr_orchestrator/agent.py`) operates and explains the fleet through function tools and progressive-disclosure skills. It never triages a log bundle end to end and never taps a touchscreen directly.

Its prompt splits into a cacheable static prefix and a dynamic per-turn suffix containing the caller, role, UTC time, queue depth, active drivers, recent failed registry runs, and read-only paths to logs, summaries, run directories, and `abr_orchestrator/AGENTS.md`.

### Orchestrator sandbox

The orchestrator's sandbox root is `<state>/scratch`, the only directory it can write to. Logs, runs, summaries, `AGENTS.md`, and `sandbox/skills/abr-orchestrator-skills/` are mounted read-only. Specialist skills are excluded so the orchestrator cannot wander into touchscreen control or protocol authoring.

On Linux, the orchestrator shell drops privileges to `$ABR_SANDBOX_USER` (`abr-sandbox`) through `sudo -u` (`deploy/sudoers.d/abr-sandbox`) and refuses to start a chat sandbox if that variable is unset. Host `nftables` (or `iptables`) rules reject all outbound traffic from `abr-sandbox`, including loopback, so a dropped shell cannot reach `127.0.0.1:8765` or the internet. macOS uses Seatbelt.

### Tools, roles, and approvals

Tools read the caller's identity and role from the server context, never from model arguments. Mutating actions write to the audit log.

- `manager`: Read-only fleet, runs, summaries, reports, live touchscreen view, SSH terminal, and `save_robot_note`.
- `developer`: Manager access plus `start_run`, `file_ticket`, `fix_driver`, `build_custom_driver` (spec and Python code), fleet robot management, automations, DevTools, and touchscreen taps.
- `operator`: Developer access except Python code custom drivers, plus `cancel_run`, `apply_driver_fix`, and `fix_screen`.
- `admin`: Full access to every action.

`cancel_run`, `file_ticket`, `apply_driver_fix`, `fix_screen`, `build_custom_driver`, and `save_robot_note` require human approval in chat. The turn pauses on an approval card, saves the pending state in `orchestrator.db`, and resumes when the user approves or rejects.

### Background sub-agents and artifacts

Slow sub-agents (`summarize`, `file_ticket`, `investigate_release_change`, `fix_driver`, `fix_screen`, and `build_custom_driver`) start in the background in the web UI and return immediately. When all background jobs for a chat finish and no turn is streaming, the server triggers a follow-up turn with their results and attaches any produced markdown artifacts. Background jobs live in process memory and do not survive a server restart.

A dedicated custom-driver chat (`conversations.agent = "custom_driver"`) uses the same orchestrator sandbox with a narrow tool set (`fleet_status`, `robot_protocols`, and `build_custom_driver`).

## 7. Skills as the policy layer

Skills live in two isolated trees under `sandbox/skills/`:

- **Orchestrator skills** (`sandbox/skills/abr-orchestrator-skills/`): Task skills (`fleet-status`, `run-control`, `failure-investigation`, `driver-repair`, `ticket-filing`, `run-summary`, and `fleet-report`), role shaping skills (`manager-brief`, `developer-deep-dive`, and `operator-handoff`), and shared references (`fleet-catalog.md` and `registry-semantics.md`).
- **Specialist skills** (`sandbox/skills/skill-context/`, `robot-log-triage/`, `error-recovery-fixit/`, `playwright-cli/`, `opentrons-odd/`, and `opentrons-flex-skills/`): Used only by specialist agents. They instruct specialists to skip the orchestrator folder.

Protocol rewriting remains disabled in the skills and codebase.

## 8. Databases and accounts

Two SQLite databases share `<state>`:

- `registry.db` (`abr_runner`): Scripts, schedules, automations, custom drivers (`custom_drivers`), runs, metrics, events, and agent invocations, using WAL mode and immediate transactions.
- `orchestrator.db` (`abr_orchestrator`): Users (`users`, password hashes using `hashlib.scrypt` with per-user salts), sessions, per-user conversations and turns, approval records, audit logs, artifacts, robot notes (`robot_notes`), user pins and preferences, and headless specialist transcripts.

Accounts register with a username and password and receive `ABR_DEFAULT_ROLE` (default `operator`). The first registered account claims any pre-existing unowned chats, artifacts, robot notes, automations, and custom drivers. Chats, artifacts, robot notes, automations, custom drivers, pins, display name, and interface language belong to the owning account, and accessing another user's resource returns `404`. The fleet, runs, and live feed stay shared.

## 9. Web surface and camera monitor

The FastAPI service (`abr_orchestrator/api.py`) serves the React app (`web/`), SSE live feed, chat streams, CDP touchscreen relay (`/api/fleet/{robot}/odd-screen`), and SSH terminal relay (`/api/fleet/{robot}/terminal`). Secrets are redacted from chat streams, invalid chat requests do not create empty conversations, concurrent turns in the same chat are rejected, and failed turns drop unanswered input from the SDK session. Fleet, runs, touchscreens, and terminals keep working even when `OPENAI_API_KEY` is unset.

While the web server runs (unless `ABR_VIDEO_MONITOR=0`), `monitor/` maintains rolling `ffmpeg` HLS buffers from each robot's camera stream and writes incident clips plus robot logs under `abr_videos/` when a run fails or enters error recovery.

## 10. Current boundaries

These boundaries are intentional or still open:

- Post-run runner hooks stay off while drivers invoke Summary and Jira directly.
- Registry runs usually leave their `summary_path` column empty because the summary agent writes into `sandbox/summaries/` instead.
- Protocol metrics in `metrics.json` are empty unless a driver drops `run_log.json` into its run directory.
- The error agent is callable directly, not wired into the soak loop or the ticket tool, so a run paused in recovery waits for a person.
- Cancelling a driver stops the host process only and leaves the robot's physical protocol running.
- In-flight background sub-agent jobs do not survive an orchestrator restart.
- Docker sets `ABR_SANDBOX_USER=abr-sandbox` for privilege drop, but does not block egress on its own. Host `nftables`, `iptables`, or container network policy must enforce egress blocking.
- CPU and memory caps are not enforced by the sandbox client itself.
- Local tracing export is disabled even when config names a trace directory.
- Orchestrator evals (`python -m abr_orchestrator.evals`) are fixture and rubric checks, not continuous scoring.

## 11. Working safely in this codebase

Before you change orchestrator behavior, read this file, `sandbox/skills/abr-orchestrator-skills/README.md`, and `abr_orchestrator/AGENTS.md`.

When diagnosing a discrepancy, check which clock you are reading. Protocol outcomes live on the robot API and touchscreen. Driver outcomes live in `registry.db` and `stderr.log`. A summary proves what happened only after its robot name and timestamp match.

Preserve the separation of roles across agents. The summary agent writes reports, the Jira agent searches and files bugs, the error agent diagnoses failures, the dashboard and screen agents touch the screen, the driver agent proposes code fixes, the custom-driver agent builds soak drivers, the orchestrator coordinates and gates writes, and the runner supervises processes. Never enable post-run hooks while drivers call Summary and Jira directly, and never cross-mount orchestrator and specialist skill trees.
