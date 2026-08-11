---
name: robot-log-triage
description: >
  Triage Opentrons robot log bundles efficiently: locate the failing command,
  error kind/code, timestamp, and supporting evidence without loading multi-MB
  logs into context. Use for any robot run failure or on-screen error when
  analyzing logs/latest, unzipped log dirs, or api.log / serial.log /
  run_log.json / odd_console.log / touchscreen.log. MUST OPEN for log-based
  diagnosis. This skill is diagnosis-only — when UI action is required next,
  open playwright-cli (do not invent taps here). SKIP pure protocol authoring
  with no log files involved.
---

# Robot Log Triage

General workflow for **any** Opentrons robot log bundle. Bundles share the same
layout and noise profile; the failing **error kind** and stack will differ every
time. Do not assume tip, collision, overpressure, or any other specific fault.

Logs are huge (`api.log` often 1–2MB+, `serial.log` larger). **Never `cat` /
full-read them.** Search surgically, then expand only ~30–80 lines around a hit.

Live pulls usually land under `logs/latest/`. An optional sample zip (for
practicing the *method*, not a fixed diagnosis) lives at
`robot-log-triage/examples/`.

## Hard rules (context budget)

1. Prefer `scripts/summarize_logs.py <log-dir>` before any manual grep.
2. Prefer `rg` / `jq` / `tail` / `sed -n` over reading whole files.
3. Cap expansions: `rg -n -C 20` or `sed -n 'START,ENDp'` — not hundreds of lines.
4. Ignore high-volume noise until a real signal is found (see references).
5. Stop once you can state: **error kind/code**, **when**, **which command or
   UI surface**, **which log proves it**. Do not keep mining.
6. **Diagnosis only.** To tap, confirm, retry, recover, or navigate the
   touchscreen, open `playwright-cli` (and follow it). Do not guess UI
   interactions from this skill.

## Bundle contents (priority order)

Same files on every robot. Open in this order; skip later ones once answered.

| Pri | File | Role |
|---|---|---|
| 1 | `run_log.json` | Structured run: `status`, `errors[]`, failed `commands[]` |
| 2 | `odd_console.log` | UI/CDP console CSV — often names the error kind |
| 3 | `api.log` | Protocol engine + hardware control (tracebacks live here) |
| 4 | `touchscreen.log` | Robot app / Sentry echoes of UI errors |
| 5 | `serial.log` | CAN/firmware detail — only after you have a timestamp |
| 6 | `server.log` | HTTP access (uvicorn) — usually secondary |
| 7 | `calibration.json` / `VERSION.json` | Metadata only |

- File roles: [references/log-map.md](references/log-map.md)
- Noise vs signal (generic patterns): [references/noise-and-signals.md](references/noise-and-signals.md)
- Method walkthrough on one sample zip: [references/worked-example.md](references/worked-example.md)

## Workflow

### 0. Locate the directory

```bash
ls -lh logs/latest/ 2>/dev/null || ls -lh .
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

### 3. UI-named error kind (`odd_console.log`)

CSV: `timestamp,level,message`. Kinds vary (`error kind <NAME>`, Sentry events,
failed requests, etc.).

```bash
rg -N '^[^,]*,ERROR,' odd_console.log \
  | rg -v 'status code 40[34]|Failed to load resource' \
  | tail -40

rg -N 'error kind |ERROR_RECOVERY|Exception|Error:' odd_console.log | tail -40
```

Take unique kinds / first-and-last occurrence — not every repeated line.

### 4. Protocol / engine truth (`api.log`)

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

### 5. Deep dive only if needed

- **Hardware at time T:** `rg -n 'Mon DD HH:MM' serial.log | head -40`, then
  expand around a non-`stop_requested` `error_code`.
- **HTTP faults:** `rg -n ' 422 | 500 ' server.log | tail -20`
- **App echo:** `rg -n 'Sentry|error kind' touchscreen.log | tail -20`

### 6. Diagnosis → action handoff

Report only:

```text
Error kind / code: <from logs — whatever this run shows>
When: <timestamp>
Evidence:
  - run_log: <failed commandType + error fields, or "idle/empty">
  - odd_console / touchscreen: <1 line>
  - api.log: <exception type + 1 summary line>
Next: <diagnose-only note, or "perform UI recovery via playwright-cli">
```

If the user/task requires fixing or recovering on the robot UI, **stop log
mining** and open:

1. `playwright-cli` — **required** for any click / snapshot / type / navigate
2. `opentrons-odd` — only if you need ODD screen-map / tap conventions after
   playwright-cli is open

## Anti-patterns

- `cat api.log`, `cat serial.log`, or pasting >100 log lines into the reply.
- Treating every `... stop_requested` firmware message as the root failure.
- Reading `serial.log` before you have a timestamp from api/odd/run_log.
- Dumping all of `run_log.json` `commands` when only failures matter.
- Special-casing one historical error kind; always re-derive from *this* bundle.
- Performing touchscreen actions without opening `playwright-cli`.
- Opening Flex protocol-authoring skills just to interpret logs.
