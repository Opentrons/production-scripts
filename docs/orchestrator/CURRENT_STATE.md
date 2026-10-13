# ABR orchestrator — current state

Phase 0 discovery. Read-only. No existing file was modified.

**Where this was measured.** This checkout is edited on a Mac and is intended to run on a Raspberry Pi. Every host command below was run on the Mac on 2026-10-06. The Pi was not reachable from this session, so Pi hardware, Docker, systemd, cron, and the live 24/7 process are recorded as unknown. The application behavior below is from this repository, which is the code that will be deployed.

**Domain.** ABR here means an Opentrons Flex assay robot used for long-run reliability testing. It is not a video adaptive-bitrate test. The scripts drive a robot touchscreen. They do not measure startup time, rebuffer, bitrate, or dropped frames.

If this file and `docs/ABR_ORCHESTRATOR_BUILD_SPEC.md` disagree, this file wins. Adaptations are in `GAP_ANALYSIS.md`.

---

## 1. Host summary

### Editing machine (measured)

| Item | Result |
|---|---|
| Kernel | Darwin 27.0.0, `arm64` (Apple M3 Max, 14 cores: 10 performance + 4 efficiency) |
| OS | macOS 27.0.1 (build 26A434). No `/etc/os-release`. `uname -m` is `arm64`, not `aarch64`. |
| RAM | 36 GB. `free` is absent. `vcgencmd` is absent. |
| Disk | About 671 GiB available on the data volume. Repo working tree is about 247 MB, mostly `.venv`. |
| Python | System `python3` is 3.14.2. `.venv` is also Python 3.14. `uv` is on PATH (`~/.local/bin/uv`). `pip`, `pipx`, and `poetry` are not on PATH. `pip` exists inside `.venv`. |
| Node | `node` v26.7.0. `npx playwright --version` is 1.63.0. |
| Docker | `docker` is not on PATH. The Python `docker` package is not installed. |
| Services | No systemd. No crontab. No tmux sessions. No screen sessions. |
| SQLite | CLI `sqlite3` 3.54.0. The `.venv` interpreter links SQLite 3.51.1. Both are newer than 3.35, so `RETURNING` works on this Mac. |

RAM is above 8 GB on the Mac. Docker is missing on the Mac. Both still have to be measured on the Pi before Phase 4.

### Target host (not measured)

The Pi’s architecture, RAM, temperature, disk, Python, Docker, systemd units, cron, and whether a driver is already running in a shell were not collected. `/opt` and `/var/lib` on this Mac contain unrelated system directories (`homebrew`, `cisco`, `postfix`). `/srv` does not exist here. No second copy of this pipeline was found there.

### Installed agent stack (this checkout)

| Package | Version | Pin |
|---|---|---|
| `openai-agents` | **0.21.1** | Unpinned in `requirements.txt` (`openai-agents`). No lockfile. |
| `openai` | 3.2.0 | `requirements.txt` says `openai>=2.45.0`. |

Verified names in 0.21.1, from the installed source:

- `agents.sandbox.SandboxAgent`, `Manifest`, `SandboxRunConfig`, `SandboxPathGrant`
- Clients: `agents.sandbox.sandboxes.unix_local.UnixLocalSandboxClient` (what the repo uses) and `agents.sandbox.sandboxes.docker.DockerSandboxClient`
- Capabilities: `Filesystem`, `Shell`, `Skills`, `Memory`, `Compaction`
- `SandboxAgent.as_tool()` is the pattern already used in the commented protocol-agent handoff
- `@function_tool(..., needs_approval=...)` exists (`agents.tool.function_tool`)
- `set_default_openai_client`, `set_default_openai_api("responses")`, and `set_tracing_disabled` exist
- Docker client accepts `network_mode="none"` (`DockerSandboxClientOptions`). The container create path that was inspected does **not** pass `mem_limit` or `nano_cpus`. CPU and memory caps would be a wrapper around Docker, not an SDK argument, unless a later read of the SDK shows otherwise.

---

## 2. Script catalog

There is one Python driver per robot under `protocol_runs/`. They share `utils/page.py` (Playwright over CDP) and `utils/launch.py`. None of them is TypeScript. None of them launches Chromium. Playwright attaches to the Chromium already running on the robot’s on-device display (ODD) at `http://<robot-ip>:9223`.

**Launch command (every driver):**

```bash
python3 main.py <robot>
# equivalent: python3 -m protocol_runs.<robot>
```

`main.py` takes one positional argument, the module name, and calls `protocol_runs.<robot>.run()`. Stop with Ctrl-C. There is no parameter CLI. Protocol name, date, IP, and setup flags are constants in the driver file.

**Parameters that matter at runtime**

| Kind | Where | Notes |
|---|---|---|
| Robot name | CLI | `abr1`, `abr2`, `abr4`, `abr5`, `abr6`, `abr7`, `abr9`, `abr10`, `abr14`, `dvt10` |
| `ROBOT_IP` | Driver constant | `robots.py` is a stale name→IP map. Drivers do not read it. |
| Protocol display name + Date Added | `Launch(...)` | Both must match a row on the protocols list |
| Setup flags | `Launch` | `confirm_values` (default True), `apply_offsets` (default True), `proceed_to_run` (default True), `setup_steps` |
| Wait timeout | `wait_for_run_outcome` | Default `timeout=0` (wait forever). Only `abr9` passes `600_000` ms. |
| Env vars | Process environment | `OPENAI_API_KEY`, optional `OPENAI_BASE_URL`, `JIRA_EMAIL`, `JIRA_API_TOKEN`. No `load_dotenv()` call exists, even though `python-dotenv` is a dependency. |

**What a driver writes.** The driver itself writes nothing. On an error it awaits `jira_agent`. On success (and, for `abr14`, also after an error) it starts `start_summary_agent` on a daemon thread. Artifacts land in `sandbox/`, not next to the driver. See section 5.

**How failure is signaled.** `wait_for_run_outcome` returns the string `"completed"` or `"error"`. `"error"` means the ODD shows `Launch recovery mode`, or a summary header that does not start with `Run completed` (`Run failed`, `Run canceled`, including warning/error variants). There is no exit-code contract.

- `abr9` on error: Jira, then `RuntimeError` (process ends, no summary, no reset).
- `abr10` and `abr14` on error: Jira, then `input("Continue [y/n]?")`. Anything other than `y`/`yes` raises `SystemExit`.
- `abr9` wait timeout: Playwright raises `TimeoutError`. That path does not call Jira.
- Other drivers: Jira on error, then `reset`, and the loop continues. Summary runs only on `"completed"`.
- `abr14` calls the summary agent after every outcome, including errors.

**Duration.** Not stored by the driver. Waits are unbounded except `abr9`’s 10-minute outcome wait. One local summary (Olink on `abr6`, 2026-10-05) records **52m 38s** over 640 commands. Physical runs are otherwise described as minutes to hours. Per-protocol typical durations are an open question.

**Metrics the code actually emits.** None of the video metrics in the build spec. A completed summary and `run_log.json` can supply:

- run status, run id, protocol id and name
- `startedAt`, `completedAt`, `createdAt`, wall duration, setup gap
- command count, slowest commands, idle gaps
- `errors[]` count, failed commands, warning count
- `hasEverEnteredErrorRecovery`
- robot name and software version

There is no `metrics.json`.

`robots.py` matches the drivers except for abr9. Each driver drives its own robot.

| Driver | IP in the driver | IP in `robots.py` | Forward protocol | Reverse protocol | Date added (fwd / rev) | Setup | After error | Summary |
|---|---|---|---|---|---|---|---|---|
| `protocol_runs/abr1.py` | 10.14.19.116 | same | Simple Normalize Long with LPD and Single Tip | Reverse Simple Normalize Long with LPD and Single Tip | 9/8/26 / 9/8/26 | Forward picks CSV `1_samplevols.csv` | Jira, continue | On success, background |
| `protocol_runs/abr2.py` | 10.14.19.173 | same | PCR Protocol with TC Auto Sealing Lid | Reverse BMS PCR Protocol | 9/21/26 / 9/21/26 | Forward picks CSV `2_samplevols.csv` | Jira, continue | On success, background |
| `protocol_runs/abr4.py` | 10.14.19.66 | same | Illumina DNA Enrichment v4 with TC Auto Sealing Lid | Reverse Illumina DNA Enrichment | 9/21/26 / 9/21/26 | Defaults | Jira, continue | On success, background |
| `protocol_runs/abr5.py` | 10.14.19.67 | same | MiSeq Library Preparation Protocol | Reverse MiSeq Library Preparation | **10/6/26 / 10/6/26** | `confirm_values=True` (same as default) | Jira, continue | On success, background |
| `protocol_runs/abr6.py` | 10.14.19.114 | same | Olink Target 96/ 48 v3 Deck Safe | Reverse Olink Target 96/48 v3 Deck | 9/17/26 / 8/25/26 | `proceed_to_run=False` | Jira, continue | On success, background |
| `protocol_runs/abr7.py` | 10.14.19.71 | same | Omega HDQ DNA Extraction: Bacteria | Reverse Omega HDQ DNA Extraction Reset | **9/23/26 / 9/23/26** | Defaults | Jira, continue | On success, background |
| `protocol_runs/abr9.py` | 10.14.19.68 | **10.14.19.124** | Thermo MagMax RNA Extraction: Cells Multi-Channel + Plate Reader NOABRFOLDER | Reverse Thermo MagMax RNA Extraction: Cells Multi-Channel | 6/17/26 / 8/24/26 | Reverse skips confirm and offsets. Outcome wait is 10 min. | Jira, then **stop** | On success only |
| `protocol_runs/abr10.py` | 10.14.19.73 | same | Flex ZymoBIOMICS Magbead DNA Extraction: Cells | Reverse Flex ZymoBIOMICS Magbead DNA Extraction: Cells | 8/26/26 / 8/26/26 | Defaults | Jira, then **ask** | On success, background |
| `protocol_runs/abr14.py` | 10.14.19.111 | same | Minipreps with 96-Channel Pipette (Return Tips) - Short Collar | Reverse of the same name | 8/31/26 / 8/31/26 | Starts by waiting for a run already on screen, then reverse, then forward | Jira, then **ask** | **After every outcome** |
| `protocol_runs/dvt10.py` | 10.14.19.113 | not listed | ABR14 fill column A1 | ABR14 empty column A1 | 8/7/26 / 8/7/26 | Skips confirm, offsets, and proceed | Jira, continue | On success, background |

`robots.py` also lists `Ultima` (10.14.19.159), `abr8` (10.14.19.70), `abr11` (10.14.19.74), `abr12` (10.14.19.69), and `abr13` (10.14.19.72). Those are in the fleet but have no driver.

`README.md`, `PROJECT_OVERVIEW.md`, and `ENGINEERING_HANDOFF.md` disagree with this table in places (abr5 date, abr7 date, abr7 agent calls, which drivers start the summary agent). The driver files are the source of truth.

---

## 3. Current execution flow

The 24/7 loop is a `while True` inside the driver. A person starts it. This repo has no systemd unit, cron entry, scheduler, or queue. On the Mac there was no tmux or screen session. How the Pi keeps the process alive was not observed.

```text
person
  python3 main.py <robot>
        │
        ▼
protocol_runs/<robot>.py  while True
        │
        ├─ connect(ip)                 Playwright CDP → robot:9223, hash #/protocols
        ├─ Launch.run()                tap setup, start the protocol
        ├─ wait_for_run_outcome()      "completed" | "error"   (UI text, not an exit code)
        │
        ├─ error → await jira_agent(ip)          blocks the loop
        │            ensure_artifacts(need_image=False)
        │            SandboxAgent "Jira agent" → create_jira_issue + attach_jira_file
        │            abr9: raise RuntimeError
        │            abr10, abr14: stdin continue prompt
        │
        └─ success (abr14: also after error)
             start_summary_agent(...)            daemon thread, does not block
               ensure_artifacts(need_image=True)
               reserve sandbox/summaries/<protocol> <local time>.md
               SandboxAgent "Summary agent"
        │
        └─ reset(page)                 Return to dashboard, else dashboard_agent, then #/protocols
             next protocol (forward ↔ reverse)
```

`abr14` is phase-shifted: the first iteration waits for a run already in progress, then launches reverse, then forward.

Network from the host process to each robot:

- TCP 9223 — ODD Chrome DevTools Protocol (required to drive the screen)
- TCP 31950 — robot HTTP API (logs, runs, images, protocol analysis)
- SSH `root@<robot-ip>` — Weston journal and `/etc/VERSION.json` (key-based; missing SSH is logged and skipped)

The only other outbound calls in code are the model gateway (OpenAI-compatible, optional `OPENAI_BASE_URL`) and `https://opentrons.atlassian.net`.

**Concurrency today.** One driver process drives one robot, one protocol at a time, because it holds one Playwright connection and loops. Nothing stops an operator from starting a second `main.py` for another robot. Every driver has its own robot, so any two drivers can run together.

---

## 4. Agent inventory

All live agents are OpenAI Agents SDK `SandboxAgent`s built in `agent/agent_setup.py` and started from `agent/agent_runner.py`. Model string passed at the call site is `openai.gpt-5.6-luna`. An unused constant `MODEL = "openai.gpt-5.6-terra"` sits in `agent_runner.py`. Provider is whatever `OPENAI_API_KEY` and optional `OPENAI_BASE_URL` point at. There is no Bedrock client and no `orchestrator.yaml`.

Sandbox: `UnixLocalSandboxClient`, manifest root `sandbox/`. Temp dirs are forced under `sandbox/.tmp` because macOS seatbelt blocks `/var/folders`. Extra read-only grants: `/private/etc/ssl`, `/etc/ssl` (outbound HTTPS). Capabilities on every agent: `Filesystem`, a `_RelativePathShell` subclass, `Skills` from `sandbox/skills/` mounted at `.agents/`. The Jira agent uses `_JiraFilesystem`, which drops the `apply_patch` tool. Network is not disabled. This is not a Docker sandbox.

Credentials are read from the process environment by host-side function tools (`JIRA_EMAIL`, `JIRA_API_TOKEN`). They are not written into the sandbox tree by this code.

Tracing export is not turned off. The SDK default can send traces to OpenAI.

### 4.1 Summary agent

| Field | Value |
|---|---|
| Framework | `SandboxAgent`, openai-agents 0.21.1 |
| Builder | `agent_setup.build_summary_agent` |
| Entry | `agent_runner.summary_agent` / `start_summary_agent` |
| Model | `openai.gpt-5.6-luna` |
| Credentials | `OPENAI_API_KEY`, optional `OPENAI_BASE_URL` |
| Trigger | In-process, after `wait_for_run_outcome`. Success path on every current driver. `abr14` also after errors. Daemon thread so the protocol loop continues. |
| Max turns | 100 |
| Tools | None beyond filesystem, shell, skills |
| Prompts | `build_prompts.build_summary_system_prompt`, `build_summary_prompt(output_path)` |
| Inputs | `ensure_artifacts(robot_ip, need_image=True)`, which identifies the run as `GET http://<ip>:31950/runs?pageLength=1` → `data[0].id`, then fills `sandbox/logs/latest/`, `sandbox/protocol_intent.json`, and `sandbox/error.jpg`. |
| Output | One new file `sandbox/summaries/<sanitized protocol> YYYY-MM-DD HH-MM-SS.md` (numeric suffix if the name exists). The prompt forbids a second copy at `run_summary.md`. Chat row titled "Summary analysis" in `<ABR_STATE_DIR>/orchestrator.db`. Token cost printed at $6 / $24 per million input / output tokens. |
| Dedupe | None. Each call creates a new file. |
| Standalone | Not a CLI. Callable as a coroutine if something imports `agent_runner`. |

The prompt requires a fixed heading outline (`# Run Summary`, then Run, Intent, What Happened, Timing, Errors, Artifacts, Verdict, Follow-up). The file on disk from 2026-10-05 is an older flat layout, so that run predates the current prompt or did not follow it.

**Redacted summary sample** (`sandbox/summaries/`, gitignored, present on this Mac):

```text
Protocol: Olink Target 96/ 48 v3 Deck Safe
Run:      95120fc1-…  status succeeded  ODD summary: unknown
Robot:    DVT2ABR6  software 10.0.0
Started:  2026-10-05T15:09:37Z
Completed: 2026-10-05T16:02:15Z
Duration: 0h 52m 38s over 640 commands
Errors: 0   Warnings: 0   Error recovery: false
Verdict: clean completion
```

**Known issues**

- The summary thread and the next loop iteration share `sandbox/logs/latest/`. The next `ensure_artifacts` deletes that directory when the run id changes. A slow summary can lose its evidence mid-read.
- `error.jpg` and `protocol_intent.json` are single global paths, not per run.
- Cost constants are hardcoded, not tied to a Bedrock price.

### 4.2 Jira agent (the one the 24/7 loop calls)

| Field | Value |
|---|---|
| Framework | `SandboxAgent`, openai-agents 0.21.1 |
| Builder | `agent_setup.build_jira_agent` |
| Entry | `agent_runner.jira_agent(robot_ip)` |
| Model | `openai.gpt-5.6-luna` |
| Credentials | `OPENAI_API_KEY`, optional `OPENAI_BASE_URL`; tools read `JIRA_EMAIL`, `JIRA_API_TOKEN` |
| Trigger | Awaited in the driver when outcome is `"error"`. Blocks the next protocol until the agent returns. |
| Tools | `ticketing/jira.py`: `create_jira_issue`, `attach_jira_file` (`@function_tool`, no `needs_approval`) |
| Prompts | `build_prompts.build_jira_system_prompt`, `build_jira_prompt` |
| Inputs | `ensure_artifacts(robot_ip, need_image=False)`. Same latest-run lookup. Image is not downloaded for Jira. |
| Jira target | Site `https://opentrons.atlassian.net`. Project **RQA**. Issue type **Bug**. Parent and `customfield_10014` set to epic **RQA-6052**. Create uses REST v2. Attach uses REST v3. |
| Description | Built by the model from the prompt template: Error summary, Run, Errors, Warnings, Error recovery, Artifacts. Title pattern `[ABR] <error kind or code> — <failing command>`, or `[ABR] run <status> — no structured error`. |
| Attachments | Log zip under `logs/latest/`, a protocol `.py` if one is in the sandbox, else `protocol_intent.json`, and `error.jpg` only when the model decides it belongs to this run. |
| Dedupe | **None in the current prompt.** It says: do not search for duplicates; always create a new issue. **Decision (2026-10-06):** the agent must first decide the failure is ticket-worthy. A missing tip is user error and is not filed. The prompt is unchanged until that gate is implemented. |
| Dry-run | None. |
| Output | Printed issue key and browse URL. Chat titled "Jira ticket". The key is not written to a local table. |
| Failure modes | Missing env vars raise `KeyError` inside the tool. HTTP errors are returned as `"<status> <body>"` strings to the model. A failed robot fetch is printed and can yield a partial bundle. SSH failure omits `weston.log` / `VERSION.json`. |

The Jira prompt tells the model to run `python3 skills/robot-log-triage/scripts/summarize_logs.py`. Skills are mounted at `.agents/`, which is the path the summary prompt uses. The `skills/` path is likely wrong inside the sandbox.

### 4.3 Error agent (diagnosis; not on the 24/7 path)

| Field | Value |
|---|---|
| Framework | `SandboxAgent` via `build_error_agent` |
| Entry | `agent_runner.error_agent` |
| Trigger | **No driver calls it.** |
| Max turns | 50 |
| Role | Root cause and a recommended fix. Protocol-agent tool is commented out. Prompt says not to drive the ODD and not to patch protocols. The runner still tries to `playwright-cli attach` the ODD. |
| Persistence | Intended to store the assistant reply and resume by `chat_id`. |
| Broken entry | `error_agent` calls `agent_setup.build_agent(...)`, which does not exist (the function is `build_error_agent`). It then calls `add_message(...)`, which is not imported in `agent_runner.py`. Both raise `NameError` before a healthy run can finish. |

### 4.4 Other agents

| Agent | Builder | Trigger | Role |
|---|---|---|---|
| Dashboard | `build_dashboard_agent` | `utils/page.reset` when the "Return to dashboard" tap fails | Clicks through to the dashboard. Watches CDP and cancels itself once the hash is `#/dashboard` and not `#/runs/`. Max 30 turns. |
| General | `build_general_agent` | Manual: `python3 test.py "<command>" --robot-ip <ip>` (default IP 10.14.19.116) | Natural-language ODD operator. Prompt forbids hardware motion, network changes, and device reset unless the command asks for that exact action. |
| Protocol | `build_protocol_agent` | Commented out | Was a repair sub-agent behind `analysis` (cloud protocol analysis). Not active. |

Skills live in `sandbox/skills/`. The router is `skill-context/SKILL.md`. Others: `robot-log-triage`, `error-recovery-fixit`, `opentrons-odd`, `playwright-cli`, `opentrons-flex-skills`, `jira-mcp-skills`, `protocol-agent`. The Jira agent is instructed not to use the Jira MCP skills; it must call the function tools.

---

## 5. Log and artifact map

There is no per-run directory. One shared sandbox folder is overwritten.

```text
sandbox/
  logs/latest/                          wiped and refilled by logs/log.py:get_logs
    <robot>_<YYYY-MM-DD>_<version>_logs.zip
    api.log  server.log  serial.log  touchscreen.log
    weston.log                          only if SSH journalctl works
    odd_console.log                     CSV
    calibration.json
    VERSION.json                        only if scp of /etc/VERSION.json works
    run_log.json
  protocol_intent.json                  single file, sandbox root
  error.jpg                             single file, sandbox root; deleted if the run has no image
  summaries/<protocol> <local timestamp>.md
  skills/                               instructions, not run evidence
  .tmp/                                 sandbox temp and playwright-cli daemon
<ABR_STATE_DIR>/orchestrator.db         all chats (web and agent runs), approvals, audit; schema versioned via PRAGMA user_version
```

`logs/log.py` collects into `latest/`, zips, then unzips so the agent can read individual files. `logs/robot_logs.py` can also be run alone:

```bash
python3 logs/robot_logs.py <robot-ip> <storage-directory>
```

`log_test.py` calls `log.get_logs("10.14.19.71")` with no other arguments.

**Run identity.** Two different lookups:

- Cache, image, and protocol intent: `GET /runs?pageLength=1`, first element `data[0].id`.
- `robot_logs.get_logs`: `GET /runs` with no page length, then `run_list[-1]`.

Those can name different runs. The cache then assumes its id matches the files `get_logs` just wrote. The cache is in-process only and does not survive a restart.

**Retention.** No retention job. `sandbox/logs/latest/` is replaced on the next collection. Summaries accumulate with no cap. On this Mac, `sandbox/logs/` is empty and `sandbox/summaries/` has two small markdown files. A checked-in example zip is about 440 KB compressed; the logs inside it are multi-megabyte (`serial.log` about 4 MB, `api.log` about 1.6 MB, `touchscreen.log` about 1.7 MB, `server.log` about 0.9 MB).

**Checked-in sample** (redacted): `sandbox/skills/robot-log-triage/examples/DVT10_2026-08-11_9.1.2-alpha.8_logs.zip`. Its `run_log.json` is status `idle` with an empty `commands` list, so it is not a finished protocol run. `weston.log` and `VERSION.json` are absent from that zip.

`api.log` shape (first lines are often benign `stop_requested` noise):

```text
Aug 03 14:43:49.200457 <thread> opentrons-api[<pid>]: Setting status bar state to StatusBarState.UPDATING
Aug 03 14:43:49.214708 <thread> opentrons-api[<pid>]: Received error message ErrorMessage(... error_code=ErrorCodeField(value=stop_requested) ...)
Aug 03 14:43:50.028327 <thread> opentrons-api[<pid>]: Resetting OT3API
```

Failure snippet from the same file:

```text
Aug 10 15:20:38 <thread> opentrons-api[<pid>]: Exception raised by protocol
opentrons.protocol_engine.errors.error_occurrence.ProtocolCommandFailedError: Error 4000 GENERAL_ERROR (ProtocolCommandFailedError): RunStoppedError: Run was cancelled
```

`odd_console.log`:

```text
timestamp,level,message
unknown,LOG,[app//opt/opentrons-app/resources/app.asar/ui/assets/index-….js] debug: Received action from main via IPC: robotUpdate:UPDATE_VERSION
```

`run_log.json` (idle sample, identifiers shortened):

```text
{
  "commands": [],
  "id": "bdd276b9-…",
  "ok": true,
  "createdAt": "2026-08-11T14:07:07.995983Z",
  "status": "idle",
  "current": true,
  "errors": [],
  "hasEverEnteredErrorRecovery": false
}
```

`calibration.json` holds robot name, software version, pull time, instruments, modules, and deck calibration. Instrument serial numbers are in that file; they are omitted here.

Playwright video, HAR, and trace files are not produced by the drivers. `playwright-cli` session debris under `sandbox/.playwright-cli/` is from interactive agent sessions, not from the 24/7 loop.

---

## 6. Secrets and config

Names only. No values were read.

| Name | Used by | Notes |
|---|---|---|
| `OPENAI_API_KEY` | Agents SDK / OpenAI client, implicitly | Documented in README. Not referenced by name in Python. |
| `OPENAI_BASE_URL` | Optional gateway base URL | Documented. Not referenced by name in Python. |
| `JIRA_EMAIL` | `ticketing/jira.py` `_auth()` | Required when a tool runs. |
| `JIRA_API_TOKEN` | `ticketing/jira.py` `_auth()` | Required when a tool runs. |
| `ODD_SHOTS` | `sandbox/skills/opentrons-odd/scripts/odd_helpers.py` | Optional path. Default `/tmp/odd-shots`. Not used by the drivers. |

`.env` is gitignored. Nothing in the Python tree calls `load_dotenv`. Today the operator exports the variables in the shell. **Decision (2026-10-06):** switch to a `.env` file and load it with `python-dotenv`, which is already a dependency. Do not commit the file. Robot IPs, protocol names, and the Jira epic are hardcoded. There is no `/etc/abr/`. The human will update `robots.py` to match the drivers; the orchestrator does not need to reconcile the two lists.

SSH to robots is `root@<ip>` with `BatchMode=yes` and `StrictHostKeyChecking=no`. That depends on a root key already loaded in the agent environment. The key path is not named in the repo.

---

## 7. Integration decision matrix

Strategy letters match the build spec. **A** means import the existing `SandboxAgent` and expose it with `as_tool()`. The host still has to call `ensure_artifacts` and, for summaries, `reserve_summary_path` before the tool runs. Those steps are outside the agent object. **Trigger kept** means the driver loop keeps calling the agent until a later cutover turns that call off.

| Agent | Built with | Integration strategy | Trigger kept? | Notes |
|---|---|---|---|---|
| Summary | Agents SDK 0.21.1 `SandboxAgent` (`build_summary_agent`) | **A** | yes | Preferred, and `.as_tool()` is already the pattern in the disabled protocol handoff. Preserve `start_summary_agent`’s path reservation and “failure in the agent must not kill the loop”. Do not fork the prompt to add an audience argument. |
| Jira | Agents SDK 0.21.1 `SandboxAgent` (`build_jira_agent`) plus `@function_tool`s | **A** | yes | This is the agent the loop calls on error. The current prompt always creates a Bug. **Decision (2026-10-06):** before filing, the agent decides whether the failure is ticket-worthy. A missing tip is user error and must not become a ticket. Chat-requested filing still needs a human approval gate in the new tool layer. The live prompt is unchanged until that behavior is implemented. |
| Error (diagnosis) | `build_error_agent`, entry point broken | **A, after the entry point is fixed** | n/a — nothing triggers it today | Do not register it as the post-run Jira hook. The spec’s single “Error/Jira” row is two agents here. |
| Dashboard | `SandboxAgent` | leave inside `reset()` | yes | Not a reporting agent. The runner should keep calling `reset()` unchanged. |
| General | `SandboxAgent` | leave as `test.py` | n/a | Manual ODD operator. Out of the post-run hook path. |
| Protocol | Commented `SandboxAgent` | do not integrate | n/a | Stays disabled. |

**B** (plain function wrapper) is the fallback only if `SandboxAgent.as_tool()` cannot host the sandbox session the agent needs. **C** (stdio MCP) is not warranted: every agent is Python in this repo.

---

## 8. Risks and open questions

### Risks already visible in code

1. Summary runs in a daemon thread against a directory the next iteration deletes.
2. `get_logs` uses `run_list[-1]` while the cache uses `data[0]` of a one-item page. A bundle can describe a different run than the cache key.
3. `error_agent` cannot complete: missing `build_agent` and missing `add_message` import.
4. Two `main.py` processes for the same driver would fight over one touchscreen. The runner allows one run per robot IP.
5. `robots.py` has abr9 at 10.14.19.124; `protocol_runs/abr9.py` uses 10.14.19.68. `test.py` defaults to abr1’s IP. The human will update the IP file; do not block on it.
6. The current Jira prompt always creates a new Bug. The approved behavior is a ticket-worthiness check first (missing tip is not ticket-worthy). Until the prompt changes, a re-fired hook still files again.
7. Traces are not pinned to a local processor.
8. Docs (`README.md`, `PROJECT_OVERVIEW.md`, `ENGINEERING_HANDOFF.md`) lag the drivers. Handoff still says abr7’s agent calls are commented out; in `abr7.py` they are live.
9. No automated tests and no CI.
10. A driver timeout, cancel, or Ctrl-C stops only the local driver. **Decision (2026-10-06):** do not also stop the protocol on the robot. Chromium stays on the robot.

### Decisions recorded 2026-10-06

| Topic | Decision |
|---|---|
| Secrets | Shell environment variables today. Switch to a gitignored `.env` file loaded with `python-dotenv`. |
| IP list | Human will update `robots.py`. The mismatch is not an orchestrator blocker. Drivers remain the launch source until that edit lands. |
| Cancel / timeout | Stop the local driver process only. Leave the robot run going. |
| Jira | Do not file every error. The agent decides if the failure is ticket-worthy. A missing tip is user error and is not ticket-worthy. |

### Open questions still open

1. Pi hardware: `uname -m`, RAM, disk free, SoC temperature, Docker installed or not, Python, systemd, cron, and whether a driver is already running. Phase 4 cannot choose a sandbox size until this exists.
2. Which robots are in the 24/7 rotation and which run 12/7.
3. Jira: is RQA-6052 still the right epic, and is there a sandbox project or a dry-run switch? The code has neither.
4. When a failure is ticket-worthy, should a repeat of the same engineering error open a new Bug or comment on the existing one? Worthiness is decided. Repeat-ticket dedupe is not.
5. Per-protocol typical duration, and whether abr9’s 10-minute wait is intentional.
6. Bedrock model id to put in config (`us.openai.gpt-6-luna` vs a 6.1 Luna id). Not checked against Bedrock in this phase.
7. Confirm per-robot concurrency (many robots at once, one run per robot) when Phase 1 starts.
