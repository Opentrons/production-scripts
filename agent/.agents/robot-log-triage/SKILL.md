---
name: robot-log-triage
description: >
  Triage Opentrons robot failures from log bundles plus the onboard error-camera
  still (error.jpg): locate the failing command, error kind/code, timestamp,
  physical deck evidence, and supporting log lines without loading multi-MB logs
  into context. Use for any robot run failure or on-screen error when analyzing
  logs/latest, unzipped log dirs, api.log / serial.log / run_log.json /
  odd_console.log / touchscreen.log, and/or error.jpg. MUST OPEN for log- or
  camera-based diagnosis. Diagnosis only for UI taps — open playwright-cli for
  on-device actions. When remediation is a protocol/deck change, hand off to
  opentrons-flex-skills via skill-context (do not invent API edits here).
  SKIP pure protocol authoring with no logs or error image involved.
---

# Robot Log Triage

General workflow for **any** Opentrons robot failure. Log bundles share the same
layout and noise profile; the failing **error kind**, stack, and deck photo will
differ every time. Do not assume tip, collision, overpressure, or any other
specific fault — and do not assume the labware layout from a prior `error.jpg`.

Logs are huge (`api.log` often 1–2MB+, `serial.log` larger). **Never `cat` /
full-read them.** Search surgically, then expand only ~30–80 lines around a hit.

Live pulls usually land under `logs/latest/`. The error-recovery camera still is
usually downloaded beside the sandbox CWD as `error.jpg`. An optional sample zip
(for practicing the *method*, not a fixed diagnosis) lives at
`robot-log-triage/examples/`.

## Hard rules (context budget)

1. Prefer `scripts/summarize_logs.py <log-dir>` before any manual grep.
2. Prefer `rg` / `jq` / `tail` / `sed -n` over reading whole files.
3. Cap expansions: `rg -n -C 20` or `sed -n 'START,ENDp'` — not hundreds of lines.
4. Ignore high-volume noise until a real signal is found (see references).
5. **Open `error.jpg` when present** and record a short physical checklist before
   finalizing the diagnosis (see [references/error-image.md](references/error-image.md)).
6. Stop once you can state: **error kind/code**, **when**, **which command or
   UI surface**, **what the camera shows (or “no image”)**, **which log proves
   it**. Do not keep mining.
7. **Diagnosis only for touchscreen.** To tap, confirm, retry, recover, or
   navigate the ODD, open `playwright-cli`. Do not guess UI interactions here.
8. **Protocol edits:** if the fix is changing a `.py` protocol / deck / tips /
   liquid handling, open Flex skills through `skill-context` — start with
   `opentrons-flex-protocol-authoring`, then only the nested skills you need.

## Bundle contents (priority order)

Same files on every robot. Open in this order; skip later text logs once
answered. Always include the camera still when it exists.

| Pri | File | Role |
|---|---|---|
| 1 | `run_log.json` | Structured run: `status`, `errors[]`, failed `commands[]` |
| 2 | `error.jpg` | Onboard deck still at failure — physical ground truth |
| 3 | `odd_console.log` | UI/CDP console CSV — often names the error kind |
| 4 | `api.log` | Protocol engine + hardware control (tracebacks live here) |
| 5 | `touchscreen.log` | Robot app / Sentry echoes of UI errors |
| 6 | `serial.log` | CAN/firmware detail — only after you have a timestamp |
| 7 | `server.log` | HTTP access (uvicorn) — usually secondary |
| 8 | `calibration.json` / `VERSION.json` | Metadata only |

- File roles: [references/log-map.md](references/log-map.md)
- Error camera how-to: [references/error-image.md](references/error-image.md)
- Noise vs signal (generic patterns): [references/noise-and-signals.md](references/noise-and-signals.md)
- Method walkthrough on one sample zip: [references/worked-example.md](references/worked-example.md)

## Workflow

### 0. Locate the directory + image

```bash
ls -lh logs/latest/ 2>/dev/null || ls -lh .
ls -lh error.jpg logs/latest/error.jpg 2>/dev/null
# If still zipped:
unzip -l path/to/*_logs.zip
unzip -o path/to/*_logs.zip -d /tmp/robot-logs && cd /tmp/robot-logs
```

### 1. Run the summarizer (preferred first pass)

```bash
python3 .agents/robot-log-triage/scripts/summarize_logs.py .
# or from host skills tree:
python3 agent/skills/robot-log-triage/scripts/summarize_logs.py agent/logs/latest
```

Prints inventory, `run_log` highlights, and filtered signal hits (noise stripped).
Treat its hits as **candidates** — confirm with a small context window.

### 2. Structured run first (`run_log.json`)

```bash
jq '{status, ok, error_count:(.errors|length), command_count:(.commands|length), hasEverEnteredErrorRecovery, protocol:(.protocol.metadata // .protocolId)}' run_log.json

jq '.errors // empty' run_log.json

jq '[.commands[]? | select(.status=="failed" or .error!=null) | {commandType,status,error,startedAt,completedAt,params}]' run_log.json
```

If `commands` is empty / status `idle`, the captured “latest run” may not be the
failed one — fall through to `odd_console.log` / `api.log` using wall-clock time
from the screen or touchscreen entries.

### 3. View the error image (`error.jpg`)

If the file exists, **read/open the image** with the available image tool and
apply the checklist in [references/error-image.md](references/error-image.md).

Capture only:

- Gantry approximate position / contact with labware
- Labware present, missing, or poorly seated near the failure locus
- Tips / debris / obstructions relevant to the failed command
- Match or mismatch vs the failed command params from step 2

Do not write a scenic description. If the image is absent, note `error.jpg: none`
and continue.

### 4. UI-named error kind (`odd_console.log`)

CSV: `timestamp,level,message`. Kinds vary (`error kind <NAME>`, Sentry events,
failed requests, etc.).

```bash
rg -N '^[^,]*,ERROR,' odd_console.log \
  | rg -v 'status code 40[34]|Failed to load resource' \
  | tail -40

rg -N 'error kind |ERROR_RECOVERY|Exception|Error:' odd_console.log | tail -40
```

Take unique kinds / first-and-last occurrence — not every repeated line.

### 5. Protocol / engine truth (`api.log`)

Strip routine cancel chatter first:

```bash
rg -n 'Exception raised by protocol|StatusBarState\.ERROR_RECOVERY|ProtocolCommandFailedError|ExceptionInProtocolError|error_code=ErrorCodeField\(value=' api.log \
  | rg -v 'stop_requested' \
  | tail -50
```

Expand **one** traceback or recovery window (adjust line numbers to your hit):

```bash
sed -n 'L-30,L+50p' api.log
```

Read the exception **type**, protocol line (if present), and firmware
`error_code` / severity from that window — whatever this incident produced.
Reconcile with the image observations from step 3.

### 6. Deep dive only if needed

- **Hardware at time T:** `rg -n 'Mon DD HH:MM' serial.log | head -40`, then
  expand around a non-`stop_requested` `error_code`.
- **HTTP faults:** `rg -n ' 422 | 500 ' server.log | tail -20`
- **App echo:** `rg -n 'Sentry|error kind' touchscreen.log | tail -20`

### 7. Diagnosis → action handoff

Report only:

```text
Error kind / code: <from logs — whatever this run shows>
When: <timestamp>
Failed command: <commandType + key params, or unknown>
Camera (error.jpg):
  - <gantry / slot observation>
  - <labware / tips / obstruction — or "no image">
Evidence:
  - run_log: <failed commandType + error fields, or "idle/empty">
  - odd_console / touchscreen: <1 line>
  - api.log: <exception type + 1 summary line>
Root cause (1 line): <combine logs + camera; note contradictions>
Next:
  - <UI recovery via playwright-cli>, and/or
  - <protocol/deck fix via opentrons-flex-skills (name which)>
```

#### Handoff rules

| Need | Open next |
|---|---|
| Tap / confirm / retry / navigate on the ODD | `playwright-cli` (required); then `opentrons-odd` if you need screen-map |
| Edit protocol, deck layout, tips, liquid handling, modules | `skill-context` → `opentrons-flex-protocol-authoring` → only matching nested Flex skills |
| Both recover on-device **and** fix the protocol | UI recovery first (or as required by the screen), then Flex authoring |

Stop log mining once the template above is filled.

## Anti-patterns

- `cat api.log`, `cat serial.log`, or pasting >100 log lines into the reply.
- Skipping `error.jpg` when it exists.
- Treating every `... stop_requested` firmware message as the root failure.
- Reading `serial.log` before you have a timestamp from api/odd/run_log.
- Dumping all of `run_log.json` `commands` when only failures matter.
- Special-casing one historical error kind or one sample photo’s deck layout.
- Performing touchscreen actions without opening `playwright-cli`.
- Opening Flex protocol-authoring skills **only** to narrate logs/photos —
  open them when remediation is a protocol or deck change.
- Inventing Protocol API / slot fixes from memory instead of Flex skills.
