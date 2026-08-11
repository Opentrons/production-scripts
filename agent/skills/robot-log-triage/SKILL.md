---
name: robot-log-triage
description: >
  Triage Opentrons robot log bundles efficiently: locate the failing command,
  error kind, and supporting evidence without loading multi-MB logs into
  context. Use when analyzing robot errors, run failures, tip detection,
  collision/overpressure, ERROR_RECOVERY, api.log / serial.log / run_log.json /
  odd_console.log, or any logs/latest (or unzipped) robot log directory.
  MUST OPEN for error-analysis work that needs logs. SKIP pure ODD navigation
  or protocol authoring with no log files involved.
---

# Robot Log Triage

Robot log bundles are huge (`api.log` ~1–2MB / 8k+ lines, `serial.log` often
larger). **Never `cat` / full-read them.** Search surgically, then expand only
~30–80 lines of context around the hit.

Logs for a live incident land under `logs/latest/` (host) / often mirrored in
the sandbox. An annotated example zip is at
`robot-log-triage/examples/DVT10_2026-08-11_9.1.2-alpha.8_logs.zip`.

## Hard rules (context budget)

1. Prefer `scripts/summarize_logs.py <log-dir>` before any manual grep.
2. Prefer `rg` / `jq` / `tail` / `sed -n` over reading whole files.
3. Cap expansions: `rg -n -C 20` or `sed -n 'START,ENDp'` — not hundreds of lines.
4. Ignore high-volume noise until a real signal is found (see below).
5. Stop once you can state: **error kind**, **when**, **which command/labware**,
   **which log proves it**. Do not keep mining.

## Bundle contents (priority order)

Open files in this order. Skip later ones if earlier ones already answer the
question.

| Pri | File | Role |
|---|---|---|
| 1 | `run_log.json` | Structured run: `status`, `errors[]`, failed `commands[]` |
| 2 | `odd_console.log` | UI/CDP console CSV — often names `TIP_NOT_DETECTED`, etc. |
| 3 | `api.log` | Protocol engine + hardware control (tracebacks live here) |
| 4 | `touchscreen.log` | Robot app / Sentry echoes of UI errors |
| 5 | `serial.log` | CAN/firmware detail — only after you have a timestamp |
| 6 | `server.log` | HTTP access (uvicorn) — usually secondary |
| 7 | `calibration.json` / `VERSION.json` | Metadata only |

Full map: [references/log-map.md](references/log-map.md).
Noise vs signal: [references/noise-and-signals.md](references/noise-and-signals.md).
Worked DVT10 pass: [references/worked-example.md](references/worked-example.md).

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

It prints: inventory sizes, `run_log` status/errors/failed commands, and
filtered signal hits from text logs (noise stripped).

### 2. Structured run first (`run_log.json`)

```bash
# Tiny overview — do NOT dump all commands
jq '{status, ok, error_count:(.errors|length), command_count:(.commands|length), hasEverEnteredErrorRecovery, protocol:(.protocol.metadata // .protocolId)}' run_log.json

# Errors on the run object
jq '.errors // empty' run_log.json

# Only failed / errored commands (params truncated)
jq '[.commands[]? | select(.status=="failed" or .error!=null) | {commandType,status,error,startedAt,completedAt,params}]' run_log.json
```

If `commands` is empty / status `idle`, the captured “latest run” may not be the
failed one — fall through to `api.log` / `odd_console.log` using wall-clock time
from the ODD error screen or touchscreen entries.

### 3. UI error kind (`odd_console.log`)

CSV columns: `timestamp,level,message`.

```bash
# Real ERROR rows only; tip / recovery kinds first
rg -N '^[^,]*,ERROR,' odd_console.log | rg -v 'status code 40[34]|Failed to load resource' | tail -40

rg -N 'TIP_NOT_DETECTED|OVERPRESSURE|STALL|GENERAL_ERROR|ERROR_RECOVERY|error kind' odd_console.log | tail -40
```

### 4. Protocol / engine truth (`api.log`)

Filter **out** routine `stop_requested` spam before reading:

```bash
rg -n 'Exception raised by protocol|ERROR_RECOVERY|ProtocolCommandFailed|ExceptionInProtocol|error_code=ErrorCodeField\(value=(?!stop_requested)' api.log | head -40

# Or simpler high-signal set:
rg -n 'Exception raised by protocol|StatusBarState\.ERROR_RECOVERY|ProtocolCommandFailedError|ExceptionInProtocolError|collision_detected|overpressure|TipNot|tip presence|detach tip' api.log | rg -v 'stop_requested' | tail -50
```

Then expand **one** traceback window:

```bash
# Suppose hit is line 8085:
sed -n '8060,8160p' api.log
```

### 5. Deep dive only if needed

- **Hardware detail at T:** `rg -n 'TIMESTAMP_PREFIX' serial.log | head -40` then
  expand around the first real `error_code` that is not `stop_requested`.
- **HTTP 422 / run API:** `rg -n ' 422 | 500 ' server.log | tail -20`
- **App echo:** `rg -n 'Sentry|TIP_NOT|error kind' touchscreen.log | tail -20`

### 6. Answer template

Report only:

```text
Error kind: <e.g. TIP_NOT_DETECTED>
When: <timestamp>
Evidence:
  - odd_console / touchscreen: <1 line>
  - api.log: <exception type + 1 summary line>
  - run_log: <failed commandType + error.errorCode if present>
Likely cause / next action: <one sentence>
```

## Anti-patterns

- `cat api.log`, `cat serial.log`, or pasting >100 log lines into the reply.
- Treating every `Received error message ... stop_requested` as a failure.
- Reading `serial.log` before you have a timestamp from api/odd.
- Dumping all of `run_log.json` `commands` when only failures matter.
- Opening Flex protocol-authoring skills to “debug logs” — stay here + ODD if
  the fix is on-screen recovery.
