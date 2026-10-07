# ABR orchestrator — gap analysis

Phase 0. This is the delta between `docs/ABR_ORCHESTRATOR_BUILD_SPEC.md` and the repository that will be copied to the Pi. Where they conflict, the code wins. Proposed adaptations are for review. Phase 1 has not started.

The spec describes a video adaptive-bitrate lab: Playwright launches Chromium, emits rebuffer and bitrate metrics, and a summary agent plus one error/Jira agent run after each test. This repository is an Opentrons Flex reliability harness. ABR means assay robot. Playwright attaches to the robot’s existing touchscreen browser. “Metrics” are run duration, command counts, and protocol errors.

---

## What the spec assumes, and what exists

| Spec assumption | What exists | Adaptation |
|---|---|---|
| Runtime is a Raspberry Pi (`aarch64`), discovered in Phase 0. | Phase 0 ran on the editing Mac (Darwin `arm64`, 36 GB, no Docker, no systemd). The Pi was not measured. | Treat Mac facts as the dev workstation only. Repeat the Phase 0 host block on the Pi before Phase 4 and before any systemd unit is installed. |
| One host runs the 24/7 loop. | Each robot is a separate `python3 main.py <robot>` process with its own `while True`. No supervisor in the repo. | The runner’s unit of work is one robot driver, not one video script. Default concurrency is one run **per robot IP**, with many robots in parallel. A global limit of 1 would idle the rest of the lab. |
| `abr-runner` is the only thing that launches Playwright, and it can kill the Chromium process group. | Playwright connects over CDP to Chromium **on the robot**. The browser is not a child of the driver. | **Decided.** Timeout and cancel stop the local driver only. Do not call the robot HTTP API to stop the protocol. |
| Scripts take a CLI and a JSON Schema of parameters. | The only CLI argument is the robot name. Protocol name, date, IP, and setup flags are Python constants. | Catalog rows are the ten drivers. Parameter schema v1 is fixed per `script_id` (no free-form params), plus the constants already in the file. Do not invent video-script parameters. |
| Exit codes distinguish success, failure, and timeout. | Outcome is the string `"completed"` or `"error"` from on-screen text. `abr9` raises `RuntimeError`. `abr10` and `abr14` can `SystemExit`. A Playwright timeout is an exception, not `"error"`. | Map `"completed"` → `succeeded`, `"error"` → `failed`, driver exception / killed pid → `crashed`, explicit cancel → `cancelled`. Do not overload `failed` for a 10-minute `abr9` timeout unless the human says that timeout means a failed run. |
| Artifacts live in a run directory the script creates: logs, traces, video, HAR, `metrics.json`, `summary.md`. | Shared mutable paths: `sandbox/logs/latest/`, `sandbox/protocol_intent.json`, `sandbox/error.jpg`, and `sandbox/summaries/<protocol> <timestamp>.md`. No video, HAR, Playwright trace, or `metrics.json`. | Do not move those paths. The registry stores them. A run directory may symlink or record the summary path. `metrics.json` is produced later by an adapter that reads `run_log.json` and the summary, and it may be empty. |
| Video metrics: startup time, rebuffer, bitrate, resolution, dropped frames. | Robot metrics: status, wall duration, command count, error count, warning count, `hasEverEnteredErrorRecovery`, software version. | Replace the spec’s metric examples with those names. Healthy ranges are unknown; leave them for the human. |
| Summary agent and one Error/Jira agent. | Five agents: Summary, Jira, Error, Dashboard, General. Protocol agent is commented out. Only Summary and Jira are on the loop. Error’s entry point crashes (`build_agent` does not exist; `add_message` is not imported). | Post-run hooks call Summary and Jira only. Error stays unwired until its entry point is fixed. Dashboard stays inside `reset()`. |
| Summary writes `summary.md` and is triggered on every completion. | Summary writes a uniquely named file under `sandbox/summaries/`. It runs on success for every current driver, and also after errors on `abr14`. It is a daemon thread. | Hook the existing `summary_agent` / `start_summary_agent` behavior. Keep the filename scheme. Do not collapse history into one `summary.md`. |
| Error/Jira dedupes tickets. | Jira’s prompt forbids duplicate search and always creates a Bug in project RQA under epic RQA-6052. No dry-run and no local ticket table. | **Decided, differently from the spec.** The agent judges ticket-worthiness before creating a Bug. A missing tip is user error and must not be filed. Repeat-ticket dedupe (new Bug vs comment) is still open. Leave the current prompt unchanged until that gate is implemented. |
| Jira and cancel require human approval. | Jira tools have no `needs_approval`. The loop files a ticket with no prompt, except `abr10` and `abr14` ask whether to **continue the robot loop** after filing. | Approval belongs on the new orchestrator chat tools, not inside today’s unattended loop. The 24/7 path keeps filing immediately until cutover. |
| Model is GPT-6 Luna (or 6.1) on Bedrock via the Responses API. Model id is config. | Call sites hardcode `openai.gpt-5.6-luna`. Unused constant `openai.gpt-5.6-terra`. Optional `OPENAI_BASE_URL`. No Bedrock, no Responses-API setup in app code. | Phase 2 introduces config and a Bedrock client without editing agent prompts. Until then the existing agents keep their current model string so standalone runs do not change. |
| Tracing stays on the Pi. SDK export to OpenAI is off. | No tracing configuration. openai-agents 0.21.1 can export by default. | Phase 2 calls `set_tracing_disabled` or a local processor before any new orchestrator process starts. Do not change tracing inside the current agents in Phase 0. |
| Sandbox is Docker, no secrets, no network, read-only logs, CPU and memory caps. | `UnixLocalSandboxClient` rooted at `sandbox/`, with SSL cert grants so HTTPS works. Jira credentials are read by host function tools from the environment. Docker is not installed on the Mac. SDK 0.21.1 `DockerSandboxClient` supports `network_mode="none"`. The create path that was read does not set memory or CPU limits. | Dev can keep the Unix client. Phase 4 stops and asks before installing Docker on the Pi. Network-off is an SDK option. Resource caps need a Docker wrapper if the SDK still has no knob. Logs are not a separate read-only mount today; the agent can write anywhere under `sandbox/` except where its prompt forbids it. |
| `python-dotenv` or `/etc/abr/secrets.env` loads credentials. | Credentials are shell environment variables. `python-dotenv` is in `requirements.txt` and is never called. `.env` is gitignored. | **Decided.** Switch to a `.env` file loaded with `python-dotenv`. Names only: `OPENAI_API_KEY`, optional `OPENAI_BASE_URL`, `JIRA_EMAIL`, `JIRA_API_TOKEN`. |
| SQLite run registry with `RETURNING`. | SQLite is only `database/chats.db` (chats and messages). Mac SQLite is 3.51.1 (venv) and 3.54.0 (CLI), so `RETURNING` works here. Pi SQLite is unknown. | Phase 1 can use `RETURNING` on this Mac. Re-check `sqlite3.sqlite_version` on the Pi and fall back to `BEGIN IMMEDIATE` if it is older than 3.35. |
| Agents SDK APIs in the spec match the installed package. | openai-agents **0.21.1** is installed and unpinned. `SandboxAgent`, `Manifest`, Docker and Unix clients, `Filesystem` / `Shell` / `Skills` / `Memory` / `Compaction`, `as_tool`, `needs_approval`, `set_default_openai_client`, `set_default_openai_api`, and `set_tracing_disabled` are present. | Pin `openai-agents==0.21.1` when a lockfile is introduced. Re-read `docker.py` before relying on resource limits. |
| Existing docs describe the loop. | `README.md` and `ENGINEERING_HANDOFF.md` are behind the drivers (dates, which robots call the summary agent, abr7’s agent calls). | Phase 0 does not edit them. Later phases should treat `CURRENT_STATE.md` as the behavior source. |

---

## Integration choices (for the human to confirm)

| Agent | Choice | Why |
|---|---|---|
| Summary | **A.** `build_summary_agent(...).as_tool()`, host still runs `ensure_artifacts` and `reserve_summary_path` | It is already an in-process `SandboxAgent`. |
| Jira | **A.** `build_jira_agent(...).as_tool()` | Same. The function tools stay in `ticketing/jira.py`. |
| Error diagnosis | **A after a one-line entry-point fix**, and not as the post-run ticket hook | The spec merged two agents. Wiring the broken error agent into the loop would change production behavior and crash. |
| Dashboard, General, Protocol | No new adapter | Dashboard is part of `reset()`. General is a manual CLI. Protocol is disabled. |

`hooks.enabled` stays off until the human finishes the cutover in the spec. Until then the drivers keep their own calls, so a hook and a driver must not both run.

---

## Spec sections to change before they are implemented

1. **Phase 1 concurrency.** Default `max_concurrent_runs: 1` is per robot, not global. `abr7` and `abr14` are one robot (shared IP) and need a single slot.
2. **Phase 1 metrics and `error_signature`.** Hash a normalized protocol-engine error (error type, error code, `commandType`, slot), not a video-player line. Identical `stop_requested` teardown lines must not become the signature.
3. **Phase 1 kill test.** “No Chromium processes left behind” is the wrong assertion. **Decided:** cancel and timeout stop the local driver only. The robot protocol keeps running. The assertion is: no orphaned driver process.
4. **Phase 4 sandbox.** Ask before installing Docker on the Pi. If Docker is refused, the Unix client remains the sandbox, with the weaker isolation the code already has.
5. **Phase 5 examples** (“start the 4K soak”, “why did last night’s 4K run rebuffer?”) should become robot questions (“start abr6”, “why did the last Olink run fail?”). Persona skills should talk about protocols, recovery, and Jira, not a bitrate ladder.
6. **Phase 3 `summarize(audience=...)`.** The summary agent has no audience argument. Call it unchanged and reshape afterward, as the spec already allows.

---

## What should not change in the wrap

- Driver files keep working as `python3 main.py <robot>` until cutover.
- `utils/page.py` and `utils/launch.py` stay the only touchscreen path.
- Jira project, issue type, and epic stay RQA / Bug / RQA-6052 unless the human names a test project.
- Summary files stay under `sandbox/summaries/` with the current names.
- The protocol agent stays commented out.
- No secrets in docs, logs, or commits.

---

## Blockers before Phase 1

Resolved on 2026-10-06: secrets will move from the shell to a `.env` file; the human will fix `robots.py`; cancel stops only the local driver; Jira files only when the agent decides the failure is ticket-worthy (a missing tip is not).

Still open, and they block Phase 4 more than they block a Mac implementation of the runner:

- Pi host report (RAM, Docker, SQLite, how the loop is supervised).
- When a failure is ticket-worthy, whether a repeat of the same engineering error opens a new Bug or comments on the existing one.
