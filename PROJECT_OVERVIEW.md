# AI-ABR — Complete Project Overview

This document explains everything that was built in the `ai-abr` repository.
It is written so you can fully understand the system **without opening any
code**. Every technology used is listed along with the job it does.

---

## 1. The one-paragraph summary

AI-ABR is a Python program that keeps Opentrons Flex lab robots running
experiments 24 hours a day, 7 days a week, with no human pressing buttons.
It remotely "taps" the robot's built-in touchscreen to start a lab protocol,
waits for it to finish, then starts a second "reverse" protocol that puts the
robot's deck back the way it started, and repeats forever. When a run fails,
the program collects every relevant log from the robot and hands them to an AI
agent. The agent reads the evidence and files a bug ticket in Jira with the
logs attached. Additional AI agents write post-run reports, diagnose why a run
failed, operate the touchscreen from plain-English commands, and repair
protocols so a failed run can recover automatically.

---

## 2. Background and vocabulary

You need these terms to follow the rest of the document.

| Term | Meaning |
|---|---|
| **Opentrons Flex** | A liquid-handling lab robot. It moves pipettes, a gripper, and plates around a deck to run biology workflows such as DNA extraction or PCR setup. |
| **ABR** | "Assay development robot" (in this repo, one physical Flex used for long-term reliability testing). Robots are named `abr1`, `abr2`, …, plus one called `dvt10`. |
| **Protocol** | A Python script that tells the robot what to do (which plates go where, which liquids to move). Protocols are uploaded to the robot ahead of time. |
| **Forward protocol** | The real experiment, for example "Omega HDQ DNA Extraction: Bacteria". |
| **Reverse protocol** | A companion protocol that undoes the forward protocol (moves liquids and labware back) so the forward one can run again. Running forward → reverse → forward → … indefinitely is how the robots are stress-tested. |
| **Run** | One execution of a protocol. Every run has a unique run ID on the robot. |
| **ODD (On-Device Display)** | The robot's built-in 1024×600 touchscreen. It is actually a web app (React) running inside a Chromium browser on the robot. |
| **CDP (Chrome DevTools Protocol)** | A remote-control interface built into Chromium browsers. The Flex exposes it on network port **9223**, which lets outside software see and control the touchscreen app. |
| **Robot HTTP API** | A web API the robot serves on port **31950**. It provides health info, runs, commands, protocols, logs, and images. |
| **Labware / deck slots** | Plates, tip racks, and reservoirs ("labware") sit in a 4×4 grid of deck positions named A1 through D4. |
| **Labware offsets** | Small position corrections applied during setup so the robot hits each well precisely. |
| **Error recovery mode** | When a step fails in a recoverable way, the robot pauses and shows a "Launch recovery mode" screen instead of ending the run. The run status becomes `awaiting-recovery`. |
| **Fixit commands** | Special robot commands that can be sent while a run is paused in error recovery (for example, "home the gantry" or "move this plate"), after which the run can resume. |
| **Error camera image (`error.jpg`)** | A photo of the deck the Flex takes automatically at the moment of a failure. |
| **Jira** | Atlassian's issue tracker. Bugs are filed in project **RQA** under the epic **RQA-6052** on `opentrons.atlassian.net`. |
| **AI agent** | A large language model (LLM) given instructions, tools, and files, which works in a loop (read file, run command, think, repeat) until its task is done. |
| **Skill** | A folder of written instructions (a `SKILL.md` plus reference docs and scripts) that an agent opens only when needed, so it doesn't have to hold everything in memory at once. |

---

## 3. Technologies used and what each one does

| Technology | What it helps with in this project |
|---|---|
| **Python 3** | The whole system is written in Python. |
| **`asyncio`** (Python standard library) | Lets the program wait on slow things (a robot run that takes hours, a browser element appearing, an AI agent streaming text) without blocking. Every robot loop is an async function. |
| **`argparse`** (standard library) | Reads the command-line argument that says which robot to run (`python3 main.py abr7`). |
| **`importlib`** (standard library) | Loads the chosen robot's driver file by name at runtime, so adding a robot means adding a file with no central registry to edit. |
| **Playwright** (Python package `playwright`) | Browser-automation library. Here it **attaches to the Chromium browser already running on the robot's touchscreen** over CDP, instead of launching its own browser. It finds buttons by their text, taps them, waits for screens to appear, and reads what the screen says. This is how the robot is "driven" without a person. |
| **Chrome DevTools Protocol (CDP)** on port 9223 | The channel Playwright uses to control the touchscreen. It is also used separately to record the touchscreen's browser console messages for the log bundle. |
| **`websocket-client`** | Opens a raw WebSocket connection to the touchscreen's CDP endpoint and listens for about 3 seconds to capture console log messages. |
| **`requests`** | Makes all HTTP calls: to the robot API (port 31950), to the Jira REST API, and to the cloud Protocol Analysis service. |
| **Opentrons robot HTTP API** (port 31950) | Source of robot health, software version, the list of runs, every command in a run, protocol details, the robot's own analysis of the protocol, attached instruments and modules, calibration status, system log files, and error-camera images. |
| **SSH and SCP** (system commands) | Used to log into the robot as `root` to fetch two things the HTTP API does not provide: the Weston display-server journal (the Linux component that draws the touchscreen) and the robot's `/etc/VERSION.json` build file. Requires key-based SSH access to be set up beforehand. |
| **OpenAI Python SDK** (`openai`, version 2.45 or newer) | Low-level client for talking to the language model, and supplies the event types used to stream the model's text as it is generated. |
| **OpenAI Agents SDK** (`openai-agents`, imported as `agents`) | The agent framework. It provides `SandboxAgent` (an agent confined to a local folder), capabilities (file access, shell access, skills), function tools (Python functions the agent can call), a `Runner` that runs the agent loop and streams events, turn limits, and workflow names for tracing. |
| **Local Unix sandbox** (part of the Agents SDK, `UnixLocalSandboxClient`) | Runs each agent inside a restricted environment on the host Mac whose root is the `sandbox/` folder. The agent can read and write files and run shell commands only inside that folder, plus explicitly granted read-only paths (SSL certificate folders so HTTPS works). Temp files are redirected into `sandbox/.tmp` because the macOS sandbox ("seatbelt") blocks the normal system temp directory. |
| **Language models** | All four agents are configured to use a model called `openai.gpt-5.6-luna`. The `openai.` prefix and the optional `OPENAI_BASE_URL` setting indicate requests go through an OpenAI-compatible gateway. |
| **`python-dotenv`** | Loads secrets (OpenAI key, Jira credentials) from a `.env` file. |
| **SQLite** (standard library `sqlite3`) | A small local database file (`<ABR_STATE_DIR>/orchestrator.db`, `/var/lib/abr` on the Pi) that stores every chat, with no per-user ownership: the prompt sent and, for the error agent, the reply. It lets a diagnosis conversation be continued later by its chat ID. |
| **Jira REST API** (v2 for creating issues, v3 for attachments) | How the Jira agent creates a Bug ticket and uploads files to it. Authenticated with an email and API token. |
| **`playwright-cli`** (a separate command-line tool, installed with npm) | A command-line wrapper around Playwright that an AI agent calls from its shell to take accessibility snapshots, click, and type on the touchscreen. It is attached to the robot's touchscreen at the start of an agent session. |
| **`jq` and `grep`** (shell tools inside the sandbox) | The agents are instructed to query large JSON and log files with these instead of reading whole files, to keep the amount of text sent to the model small. |
| **Opentrons Protocol Analysis API** (a cloud service) | Uploads a protocol file and returns whether it is valid. The protocol-repair agent calls it after every edit to certify the protocol. |
| **`opentrons_simulate`** (from the `opentrons` Python package) | Offline protocol simulator used by a validation script inside the skills as a quick self-check on a protocol. |
| **JSON, CSV, ZIP** (standard library) | Log bundles are packaged as ZIP files; touchscreen console logs are written as CSV; run data and protocol intent are written as JSON. |
| **Git / GitHub** (`Opentrons` organization) | Version control. Work was merged through pull requests (for example "use-classes" and "general-agent" branches). |

---

## 4. The big picture

```text
                ┌──────────────────────────── Host Mac ───────────────────────────┐
                │                                                                  │
 you ──────────▶│  python3 main.py abr7                                            │
                │        │                                                         │
                │        ▼                                                         │
                │  Robot driver for abr7 (forward/reverse loop)                    │
                │        │  Playwright over CDP :9223                              │
                │        ├──────────────────────────────────────────────▶ Flex touchscreen
                │        │                                                         │  (taps, waits, reads)
                │        │  run ended in error?                                    │
                │        ▼                                                         │
                │  Artifact collector ── HTTP :31950, SSH, CDP ─────────────────▶ Flex robot
                │        │  writes logs, protocol intent, error photo into sandbox/│
                │        ▼                                                         │
                │  AI agent in local sandbox ──── LLM gateway (OpenAI-compatible)  │
                │        │  reads sandbox/ files + skills                          │
                │        ▼                                                         │
                │  Jira REST API ───────────────────────────────▶ opentrons.atlassian.net
                │                                                                  │
                │  SQLite (orchestrator.db) records the agent conversation       │
                └──────────────────────────────────────────────────────────────────┘
```

The system has five layers:

1. **Robot drivers** — one small file per robot that defines which two
   protocols to alternate and how.
2. **Touchscreen automation helpers** — reusable functions that connect to
   the touchscreen, tap things, pick a protocol, detect how a run ended, and
   return to the protocol list.
3. **Artifact collection** — code that pulls every diagnostic file from the
   robot into a folder the AI can read.
4. **AI agents** — four agent types with carefully written instructions and a
   library of skills.
5. **Outputs** — Jira tickets, a run-summary report file, streamed console
   output, cost printouts, and a conversation database.

---

## 5. How a 24/7 run works, step by step

### 5.1 Starting it

The operator runs `python3 main.py <robot-name>` (for example `abr7`). The
program loads the driver file for that robot and calls its main loop. Running
a driver file directly (`python3 -m protocol_runs.abr7`) does the same thing.
It runs until someone presses Ctrl-C or a driver deliberately stops.

Before starting, the robot's touchscreen should be idle (not mid-run, no
pop-up open). The driver navigates to the protocols list itself.

### 5.2 Connecting to the touchscreen

The program asks Playwright to connect to `http://<robot-ip>:9223`, grabs the
page that is already displayed on the touchscreen, and changes the page's URL
"hash" to `#/protocols`. The touchscreen app uses hash-based routing, so
changing the hash is equivalent to navigating to a screen, and it works even
from screens that have no navigation bar.

### 5.3 Launching a protocol

A reusable **Launch** object describes one protocol and how its setup screens
behave. When told to run, it performs this exact sequence of taps, waiting
**with no time limit** for each control to appear (robots can take an
unpredictable time to prepare):

1. Find the protocol in the list by its **name** *and* its **Date Added**
   value. Names can repeat when a protocol is re-uploaded, so the date (for
   example `9/22/26`) picks the correct copy. If no row matches, it raises an
   error.
2. Tap that row.
3. Tap **Start setup**.
4. Tap any robot-specific extra steps, in order. Two robots use this to pick
   a CSV input file: tap "CSV File", tap the file name (for example
   `1_samplevols.csv`), then tap the "Back to previous page" button.
5. Tap **Confirm values** (can be turned off per robot).
6. Tap **Labware Offsets**, then **Apply offsets** (can be turned off).
7. Tap the **play** button.
8. Tap **Start run**.
9. Tap **Proceed to run** (can be turned off for protocols that don't show
   that screen).

**How a "tap" works:** the program finds the element by its visible text (or
a more specific selector), waits for it to be visible, scrolls it into view,
measures its on-screen rectangle, and clicks the exact center with a mouse
event. It then waits 1.5 seconds for the screen to settle. Clicking by
coordinates mimics a real finger, which is what the touchscreen app expects.

### 5.4 Waiting for the run to end

The program waits (by default forever) until one of two things appears:

- A **run summary header** starting with "Run completed", "Run failed", or
  "Run canceled" (this includes "Run completed with warnings" and "Run
  canceled with errors").
- A **"Launch recovery mode"** button, meaning the run hit a recoverable error
  and paused.

It then classifies the outcome:

- Recovery screen visible → **error**.
- Summary header starts with "Run completed" → **completed**.
- Any other summary header (failed or canceled) → **error**.

For summary screens, it taps near the top-left corner of the screen (where
the summary's close control is) and waits up to 5 minutes for the "Return to
dashboard" button.

### 5.5 Handling an error

On an error, most drivers call the **Jira agent** (section 7.3), which
collects the logs and files a Bug ticket. What happens after that depends on
the robot (see the table in section 6): most continue automatically, some ask
the operator on the keyboard whether to continue, and one stops the program.

### 5.6 Resetting for the next protocol

1. Tap **Return to dashboard**.
2. Wait until the app has actually navigated to the dashboard. This is
   important: the tap starts an asynchronous "dismiss run" operation, and when
   it finishes the app forces a jump to the dashboard. If the program
   navigated elsewhere before that happened, the app would override it.
3. Navigate to `#/protocols`.
4. Wait until the "Date Added" column header appears, which proves the
   protocol list has finished loading (it is briefly empty while data loads).

Then the loop launches the other protocol (forward ↔ reverse) and repeats.

### 5.7 The standard loop in plain words

```text
connect to the touchscreen
forever:
    for each of [forward protocol, reverse protocol]:
        launch it
        wait for it to end
        if it ended in error: run the Jira agent
        return to the protocol list
```

---

## 6. The robots that are configured

Each robot has its own driver file in `protocol_runs/`. The driver contains the
robot's IP address, the two protocol names exactly as they appear on the
touchscreen, the Date Added value for each, and any setup differences.

| Driver | Robot IP | Forward protocol | Reverse protocol | Date Added (fwd / rev) | Setup differences | After an error |
|---|---|---|---|---|---|---|
| `abr1` | 10.14.19.116 | Simple Normalize Long with LPD and Single Tip | Reverse Simple Normalize Long with LPD and Single Tip | 9/8/26 / 9/8/26 | Forward picks CSV `1_samplevols.csv` | Jira ticket, continue |
| `abr2` | 10.14.19.173 | PCR Protocol with TC Auto Sealing Lid | Reverse BMS PCR Protocol | 9/21/26 / 9/21/26 | Forward picks CSV `2_samplevols.csv` | Jira ticket, continue |
| `abr4` | 10.14.19.66 | Illumina DNA Enrichment v4 with TC Auto Sealing Lid | Reverse Illumina DNA Enrichment | 9/21/26 / 9/21/26 | None | Jira ticket, continue |
| `abr5` | 10.14.19.67 | MiSeq Library Preparation Protocol | Reverse MiSeq Library Preparation | 9/21/26 / 9/21/26 | Skips "Confirm values" | Jira ticket, continue |
| `abr6` | 10.14.19.114 | Olink Target 96/ 48 v3 Deck Safe | Reverse Olink Target 96/48 v3 Deck | 9/17/26 / 8/25/26 | Skips "Proceed to run" | Jira ticket, continue |
| `abr7` | 10.14.19.71 | Omega HDQ DNA Extraction: Bacteria | Reverse Omega HDQ DNA Extraction Reset | 9/22/26 / 8/28/26 | None | Jira ticket, continue |
| `abr9` | 10.14.19.68 | Thermo MagMax RNA Extraction: Cells Multi-Channel + Plate Reader NOABRFOLDER | Reverse Thermo MagMax RNA Extraction: Cells Multi-Channel | 6/17/26 / 8/24/26 | Reverse skips "Confirm values" and offsets | Jira ticket, then **stops the program** |
| `abr10` | 10.14.19.73 | Flex ZymoBIOMICS Magbead DNA Extraction: Cells | Reverse Flex ZymoBIOMICS Magbead DNA Extraction: Cells | 8/26/26 / 8/26/26 | None | Jira ticket, then **asks the operator** "Continue [y/n]?" |
| `abr14` | 10.14.19.111 | Minipreps with 96-Channel Pipette (Return Tips) - Short Collar | Reverse Minipreps with 96-Channel Pipette (Return Tips) - Short Collar | 8/31/26 / 8/31/26 | Starts by **waiting for a run already in progress**, then alternates | Jira ticket, asks "Continue [y/n]?"; also runs the **Summary agent after every run** and prints its token cost |
| `dvt10` | 10.14.19.113 | ABR14 fill column A1 | ABR14 empty column A1 | 8/7/26 / 8/7/26 | Skips confirm, offsets, and proceed | Jira ticket, continue |

A file called `robots.py` keeps a quick-reference list of robot names and
their IP addresses. Each driver carries its own IP, so a driver is fully
self-contained.

**To add or change a robot:** copy a driver, then set the IP, the two
protocol names, the two Date Added values, and the setup options. Both
protocols must already be uploaded to the robot.

---

## 7. The AI agents

Five agent types are built. All use the OpenAI Agents SDK, the
`openai.gpt-5.6-luna` model, and the same local sandbox rooted at the
`sandbox/` folder. Each agent's output is streamed to the terminal as it is
generated.

Every agent receives:

- **Filesystem capability** — read and write files inside `sandbox/`.
- **Shell capability** — run commands inside `sandbox/` (for example `jq`,
  `grep`, `python3`).
- **Skills capability** — the skill library from `sandbox/skills/` is mounted
  inside the sandbox at `.agents/`.

Each agent also gets a long **system prompt** (its standing instructions) and
a short **user prompt** (the specific request).

### 7.1 How evidence reaches the agents (the artifact cache)

Before the Summary, Error, or Jira agent starts, the program makes sure the
robot's evidence for the **latest run** is on disk:

1. Ask the robot for its most recent run ID.
2. If that run was already collected during this program session, reuse it
   (downloading the error photo if this agent needs it and it is missing).
3. Otherwise, collect a full log bundle, fetch the protocol intent, and
   (if requested) download the error photo.

This prevents, for example, the Jira agent and the Summary agent from both
spending minutes downloading the same logs for one run. The cache is held in
memory for the life of the program. The Summary and Error agents always make
sure the deck photo is present, since they analyze it.

### 7.2 Summary agent (post-run report)

- **When it runs:** only in the `abr14` driver, after every run.
- **Purpose:** a factual, read-only report of what happened in the run.
- **Rules:** it must not touch the robot, the touchscreen, or any protocol;
  its only allowed write is `sandbox/run_summary.md`. Up to 100 reasoning
  turns.
- **Method:** first run the log summarizer script, then query `run_log.json`
  with `jq` and search text logs with `grep` in small windows. It must first
  confirm the files describe the run that just finished. All durations must be
  computed from timestamps, never guessed.
- **Report contents:** protocol name and ID; run ID and status; robot name and
  software version; start, end, and total duration; command count; the 3–5
  slowest commands; long idle gaps and what caused them; every error (kind,
  time, failing command); warnings with counts; whether error recovery was
  ever entered and how it resolved; a count of filtered noise lines; missing
  or stale files; a verdict ("clean completion", "completed with warnings",
  "completed after recovery", or "did not complete"); and suggested follow-up.
- After it finishes, the program prints the token usage and cost, priced at
  $6 per million input tokens and $24 per million output tokens.

### 7.3 Jira agent (bug filing) — the one used in the 24/7 loop

- **When it runs:** whenever a driver sees a run end in error.
- **Purpose:** create exactly one new Jira Bug describing **what** failed.
- **Rules:** it must **not** diagnose the cause, suggest a fix, search for
  duplicate tickets, or touch the robot. It always creates a new ticket.
- **Tools it can call:**
  - `create_jira_issue(summary, description)` — creates a Bug in project RQA,
    parented to epic RQA-6052, and returns the issue key and link.
  - `attach_jira_file(issue_key, path)` — uploads a file from the sandbox to
    that ticket.
- **Ticket title pattern:** `[ABR] <error kind or code> — <failing command and
  key parameters>`, or `[ABR] run <status> — no structured error` if the run
  recorded no structured error.
- **Ticket body sections:** Error summary (1–3 factual sentences); Run details
  (robot, software, protocol, run ID, status, start, end, duration); Errors
  with count; Warnings with count; Error recovery (whether it happened, not
  how to fix it); Artifacts.
- **Attachments:** the log ZIP; the protocol source `.py` for the run
  (or the protocol-intent JSON); and `error.jpg` when its timestamp falls
  within this run.
- **Reply:** the issue key, the link
  `https://opentrons.atlassian.net/browse/<KEY>`, and which attachments
  succeeded.

### 7.4 Error agent (root-cause diagnosis)

- **Purpose:** explain *why* a run failed and recommend a recovery path. Up
  to 50 turns. Its full conversation (prompt and reply) is saved to the
  database, and a diagnosis can be continued later by passing its chat ID.
- **Browser access:** the session is attached to the robot's touchscreen
  through `playwright-cli` when it starts.
- **Evidence order:** logs (via the triage skill), the error photo, the
  protocol intent from the robot (treated as the truth about what was
  supposed to happen), and a local protocol `.py` (treated as possibly stale).
- **Core method — the per-load table:** before naming a cause, the agent must
  write one row per piece of labware or module showing where the protocol
  **intended** it, where the software **claimed** it was, and where the photo
  **observed** it, with a verdict (agree / disagree / unknown). A physical
  mismatch outranks whatever error label the software reported, because the
  label is often just a downstream symptom. If everything agrees, the logged
  error is the root cause.
- **Recovery:** if the run is still paused in error recovery and can continue,
  it follows the fixit skill (HTTP commands to home, recover the gripper,
  resume, or stop). When a protocol change would fix the problem, it writes
  up the exact change needed in its recommended fix; the Protocol agent
  (section 7.6) is the component that edits protocols.
- **Output:** error kind and code, when it happened, the failing command,
  what the photo shows, protocol findings, the per-load table, the root
  cause, and a concrete recommended fix.

### 7.5 General agent (natural-language touchscreen operator)

- **Purpose:** take an instruction in plain English ("go to protocols",
  "open the latest protocol", "apply offsets") and carry it out on the
  touchscreen.
- **How to use it:** `python3 test.py "your command" --robot-ip <ip>`, or run
  `python3 test.py` and type the command when asked.
- **Method:** always observe the current screen first, map the words to
  screens using the touchscreen skill, act, then verify with a fresh snapshot
  or the current URL hash. Text fields must be filled by tapping the
  on-screen keyboard because simulated typing doesn't work on this app.
- **Safety rules:** never press anything that moves hardware (Start setup,
  play, Start run, Home gantry, Drop tips, etc.), drops the network
  connection (Restart robot, Wi-Fi changes), or erases data (Device Reset)
  unless the command explicitly asks for that exact action. Ambiguous
  commands get the safest reversible interpretation.
- **Reply:** the command it understood, the taps it made, the screen it ended
  on, and anything that blocked it. It only claims success after checking
  the screen.

### 7.6 Protocol agent (automatic protocol repair)

- **Purpose:** fix a failed run without a human rearranging the deck. It
  either patches the failing protocol so its labware positions and commands
  match what the camera shows on the deck, or writes a companion "rearrange"
  protocol that uses the gripper to move labware into the order the original
  protocol expects and then continues the work.
- **Input:** a repair brief from the Error agent (root cause, the per-load
  table, the required change, and the protocol path), plus the logs, photo,
  and protocol intent. Up to 30 turns.
- **Method:** it opens the Flex protocol-authoring skills and only the
  technique skills the change needs, and prefers a minimal patch over a full
  rewrite.
- **Analysis gate:** after every create or edit it calls an `analysis` tool
  that uploads the protocol to the cloud Protocol Analysis API. "ok" means
  the protocol is valid; "not-ok" means it reads the analysis results,
  repairs the same change, and re-checks until it passes.
- **Diff gate:** it compares its edit against the original and confirms a
  real functional change (a deck slot, well, volume, nozzle setting, or
  command sequence), not just renaming or reformatting.
- **Output:** the edited or new protocol path, a change summary, the
  functional diff, and the latest analysis result.
- **Boundaries:** it never touches the touchscreen.

---

## 8. What evidence is collected from the robot

When an agent needs evidence, the program deletes the previous
`sandbox/logs/latest/` folder, collects a fresh bundle, zips it, and unzips it
back into that folder so the agent can read individual files.

| File | Where it comes from | What it tells you |
|---|---|---|
| `api.log` | Robot HTTP API, last 10,000 records | The protocol engine and hardware control; contains Python tracebacks when things fail. Often 1–2 MB. |
| `server.log` | Robot HTTP API | The robot's web server, including failed HTTP requests. |
| `serial.log` | Robot HTTP API | Low-level firmware messages (motors, sensors). Very large; only useful once you know the timestamp. |
| `touchscreen.log` | Robot HTTP API | The touchscreen app's own log. |
| `weston.log` | SSH, `journalctl` for the Weston process | The Linux display server that draws the touchscreen. |
| `odd_console.log` | CDP WebSocket, ~3 seconds of listening | Browser console messages from the touchscreen app, as CSV (timestamp, level, message). Often names the error kind shown on screen. |
| `calibration.json` | Robot HTTP API | Robot name, software version, when the pull happened, attached instruments, attached modules, deck calibration status. |
| `VERSION.json` | SCP of `/etc/VERSION.json` | Exact robot software build. |
| `run_log.json` | Robot HTTP API | The most important file: the run's status, error list, whether it ever entered error recovery, **every command** (fetched in pages of 100) with timestamps and results, protocol details, robot name and serial number, and pipette serial numbers per mount. |
| `<robot>_<date>_<version>_logs.zip` | Created locally | All of the above in one file; this is what gets attached to Jira. |

Two more files are written directly into `sandbox/`:

- **`protocol_intent.json`** — fetched from the robot's own analysis of the
  protocol that the latest run used. It keeps only the protocol ID, upload
  time, file names, and the "load" commands (which labware, module, and
  pipette went into which slot) plus any nozzle-layout configuration. This is
  the authoritative answer to "what was supposed to be on the deck", because a
  local copy of the protocol might be out of date.
- **`error.jpg`** — the deck photo the robot took for the latest run, if any.
  If the run has no photo, any old `error.jpg` is deleted.

The log collector can also be run on its own:
`python3 logs/robot_logs.py <robot-ip> <output-folder>`.

---

## 9. The skills library

Skills are instruction manuals the agents open on demand. They follow a
"progressive disclosure" design: the agent reads a short description first
and opens the full text, references, or scripts only if the task needs them.
This keeps the model's context small and its behavior consistent. Every agent
is told to open the router skill first.

| Skill | What it teaches the agent |
|---|---|
| **skill-context** (the router) | Always opened first. A catalog of every skill, which one to open for which task, and shell commands for reading only the needed parts. |
| **robot-log-triage** | The full procedure for investigating a failed run without reading multi-megabyte logs: run the summarizer, query the run JSON, inspect the photo independently, read the protocol intent, build the intended/claimed/observed table, then write a structured root-cause report. Includes reference notes on each log file, how to read the photo, noise vs. real signals, and a worked example (with a real sample log bundle from `dvt10`). |
| **robot-log-triage summarizer script** | A Python script that prints a compact overview of a log folder: file sizes, whether an error photo and protocol files exist, the protocol intent, run status and errors, failed commands (with the labware and slot they touched), calibration info, and filtered "signal" lines from each text log (collisions, overpressure, tip not detected, stalls, error codes) with counts, while discarding known noise. |
| **error-recovery-fixit** | How to recover a run paused in error recovery by sending HTTP "fixit" commands to the robot, then resuming or stopping. Includes a command reference. |
| **opentrons-odd** | How the touchscreen app works: its routes, navigation bar vs. detail screens, widgets, scrolling inside the app's inner container, the on-screen keyboard requirement, and a list of dangerous buttons. Includes a helper script (find, tap, scroll, type on the on-screen keyboard, flag dangerous buttons), a screen map, interaction patterns, and an early Playwright prototype that the touchscreen helpers evolved from. |
| **playwright-cli** | How to use the `playwright-cli` command-line tool (snapshots, clicks, typing, sessions, tracing, video, request mocking, test generation). |
| **opentrons-flex-skills** (10 nested skills) | Expert knowledge for writing Flex protocols: overall authoring scaffold, deck layout rules, tip management, accurate liquid handling, magnetic-bead cleanup, gripper labware moves, and the thermocycler, temperature, and heater-shaker modules, plus a simulation/validation skill with a script that syntax-checks a protocol and runs the Opentrons simulator. The Protocol agent uses these to write and patch protocols; the Error agent uses them to check whether a protocol is legal after the deck table is done. |
| **jira-mcp-skills** (4 nested skills) | How to work with Jira through Atlassian's Rovo MCP server: connecting, searching with JQL, looking up project metadata, and creating, editing, commenting on, and transitioning issues. |
| **protocol-agent** | The workflow for handing a diagnosed failure to the Protocol agent and for the Protocol agent's repair process (brief contents, analysis gate, diff gate). |

---

## 10. Folder-by-folder layout

| Path | What it holds |
|---|---|
| `main.py` | Entry point: `python3 main.py <robot>` loads and runs that robot's driver. |
| `protocol_runs/` | One driver file per robot (section 6). |
| `utils/page.py` | Touchscreen helpers: connect, navigate by URL hash, tap, find a protocol row, detect run outcome, reset to the protocol list. |
| `utils/launch.py` | The Launch object that walks a protocol's setup screens and starts it. |
| `robots.py` | Quick-reference list of robot names and IP addresses. |
| `agent/agent_runner.py` | Functions that start each agent: prepare evidence, create a database chat, start a sandbox session, run the agent, stream output. |
| `agent/agent_setup.py` | Builds each agent (model, instructions, tools, capabilities) and the sandbox configuration. |
| `agent/build_prompts.py` | All system prompts and user prompts. Importing it also creates the database tables. |
| `logs/robot_logs.py` | Collects the full log bundle into a ZIP. |
| `logs/log.py` | Refreshes `sandbox/logs/latest/`, downloads `error.jpg`, writes `protocol_intent.json`. |
| `logs/artifact_cache.py` | The per-run evidence cache (section 7.1). |
| `logs/analysis.py` | Client for the cloud Protocol Analysis service, used by the Protocol agent's analysis gate. |
| `logs/token_count.py` | Prints token usage and cost for an agent run. |
| `ticketing/jira.py` | The two Jira tools (create Bug, attach file). |
| `database/db_setup.py` | Ensures `orchestrator.db` exists and is migrated (schema lives in `abr_orchestrator/store.py`). |
| `database/database.py` | Create a chat, add a message, read a chat's history. |
| `sandbox/` | The agents' working folder. Contains `skills/`, the collected evidence, `run_summary.md`, a `.tmp/` folder, an Opentrons simulator config (`.opentrons/`), and `protocol/fill_column_a1.py` (the sample "ABR14 fill column A1" protocol used on `dvt10`). |
| `test.py` | Manual runner for the General agent. |
| `log_test.py` | Manual script that collects logs from 10.14.19.71 without running anything else. |
| `README.md` | Operator quick-start. |
| `ENGINEERING_HANDOFF.md` | Engineering handoff notes. |

The `.gitignore` excludes the virtual environment, `.env`, caches, and runtime
evidence in `sandbox/` (logs, protocol intent, run summary).

---

## 11. Setting it up and running it

**Install:**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
```

**Create a `.env` file** with:

```text
OPENAI_API_KEY=...
OPENAI_BASE_URL=...     # optional, for the model gateway
JIRA_EMAIL=...          # needed for Jira tickets
JIRA_API_TOKEN=...      # needed for Jira tickets
```

**Network requirements** from the host Mac to each robot:

- Port **9223** (touchscreen control over CDP) — required.
- Port **31950** (robot HTTP API) — required for logs and agents.
- **SSH as root** with key-based login — used for the Weston log and
  version file.

**Run a robot:** `python3 main.py abr7`. Stop with Ctrl-C.

**Additional tools** for the Error and General agents: `playwright-cli`
(touchscreen control from the agent's shell) and the `opentrons` package
(protocol simulation).

---

## 12. How the design fits together (why it was built this way)

- **Drive the real touchscreen, not an API shortcut.** Starting runs through
  the same touchscreen a lab technician uses tests the full product
  experience, including the UI, over thousands of cycles.
- **Attach, don't launch.** Playwright connects to the browser that is
  already on the robot, so what the program sees is exactly what is on the
  screen.
- **Wait without time limits.** Physical runs last from minutes to many
  hours, so waits default to "forever" instead of guessing durations.
- **Collect evidence from every layer.** A failure might originate in the
  firmware, engine, web server, display server, or touchscreen app, so the
  bundle includes all of them plus the photo and the robot's own record of
  what was intended.
- **Keep AI context small.** Logs are too large to feed to a model, so the
  agents run a summarizer first and then search precisely.
- **Separate jobs across agents.** Reporting, filing tickets, diagnosing, and
  touching the robot are split into different agents with strict rules, so an
  agent that only needs to file a ticket cannot accidentally move hardware.
- **Sandbox the agents.** Each agent works inside one folder with limited
  permissions, so it can run shell commands safely on the host machine.
- **Physical evidence beats software labels.** The diagnosis method treats
  the photo and the protocol intent as higher authority than the error name
  the software reported.
