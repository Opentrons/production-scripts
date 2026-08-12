---
name: robot-log-triage
description: >
  Triage Opentrons robot failures from logs, the onboard error-camera still
  (error.jpg), and a manually provided protocol source (prefer protocol.py):
  locate the failing command, error kind/code, timestamp, physical deck
  evidence, and whether the protocol's intended deck/tips/liquids match reality
  — without loading multi-MB logs into context. Use for any robot run failure
  when analyzing logs/latest, error.jpg, and/or a provided protocol .py.
  MUST OPEN for diagnosis. Diagnose first, then hand off: open playwright-cli
  for on-device UI recovery; evaluate the protocol with opentrons-flex-skills
  via skill-context (do not invent API rules); when an automated protocol fix
  can recover the run (including deck mismatches vs error.jpg), open
  protocol-agent and call protocol_agent — prefer that over asking a human to
  reseat the deck; do not rewrite the protocol yourself.
  SKIP pure protocol authoring with no failure evidence.
---

# Robot Log Triage

General workflow for **any** Opentrons robot failure. Log bundles, camera
stills, and protocols share shapes; the failing **error kind**, deck photo, and
protocol contents will differ every time. Do not assume tip, collision,
overpressure, a prior photo's layout, or a prior protocol's slots.

Logs are huge (`api.log` often 1–2MB+, `serial.log` larger). **Never `cat` /
full-read them.** Search surgically, then expand only ~30–80 lines around a hit.

Live pulls usually land under `logs/latest/`. Camera still is usually beside
the sandbox CWD as `error.jpg`. Protocol source is **manually placed** in the
same CWD (prefer `protocol.py`) — the harness does not fetch it yet.

## Hard rules (context budget)

1. Prefer `scripts/summarize_logs.py <log-dir>` before any manual grep.
2. Prefer `rg` / `jq` / `tail` / `sed -n` over reading whole files.
3. Cap expansions: `rg -n -C 20` or `sed -n 'START,ENDp'` — not hundreds of lines.
4. Ignore high-volume noise until a real signal is found (see references).
5. **Open `error.jpg` when present** ([references/error-image.md](references/error-image.md)).
6. **Read `protocol.py` when present** ([references/protocol.md](references/protocol.md));
   use Flex skills to evaluate it — do not invent API/deck rules.
7. **Reconcile before diagnosing.** When protocol and/or camera exist, complete
   the expected-vs-observed check (workflow §5) before locking a root cause.
   Log/UI error kinds are symptom candidates, not ground truth for physical setup.
8. Stop once you can state: **error kind/code**, **when**, **failing command**,
   **camera**, **protocol findings**, **reconciliation**, **root cause**,
   **recommended fix**.
9. **Diagnosis only for touchscreen.** To tap, confirm, retry, recover, or
   navigate the ODD, open `playwright-cli`. Do not guess UI interactions here.

## Evidence set (priority order)

| Pri | Artifact | Role |
|---|---|---|
| 1 | `run_log.json` | Structured run: `status`, `errors[]`, failed `commands[]` |
| 2 | `error.jpg` | Onboard deck still at failure — physical ground truth |
| 3 | `protocol.py` (or provided `.py`) | Intended loads, slots, tips, liquid handling — **manually supplied** |
| 4 | `odd_console.log` | UI/CDP console CSV — often names the error kind |
| 5 | `api.log` | Protocol engine + hardware control (tracebacks) |
| 6 | `touchscreen.log` | App / Sentry echoes |
| 7 | `serial.log` | Firmware detail — only after you have a timestamp |
| 8 | `server.log` / calibration / VERSION | Secondary / metadata |

- File roles: [references/log-map.md](references/log-map.md)
- Error camera: [references/error-image.md](references/error-image.md)
- Protocol review: [references/protocol.md](references/protocol.md)
- Noise vs signal: [references/noise-and-signals.md](references/noise-and-signals.md)
- Method walkthrough: [references/worked-example.md](references/worked-example.md)

## Workflow

### 0. Locate artifacts

```bash
ls -lh logs/latest/ 2>/dev/null || ls -lh .
ls -lh error.jpg protocol.py *.py 2>/dev/null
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

Treat hits as **candidates** — confirm with a small context window.

### 2. Structured run (`run_log.json`)

```bash
jq '{status, ok, error_count:(.errors|length), command_count:(.commands|length), hasEverEnteredErrorRecovery, protocol:(.protocol.metadata // .protocolId)}' run_log.json

jq '.errors // empty' run_log.json

jq '[.commands[]? | select(.status=="failed" or .error!=null) | {commandType,status,error,startedAt,completedAt,params}]' run_log.json
```

If `commands` is empty / status `idle`, fall through to odd_console / api.log.

### 3. View the error image (`error.jpg`)

Read/open the image; apply [references/error-image.md](references/error-image.md).
Inventory the deck **independently of the log narrative** first (what is where,
gantry pose, seating, occlusions). Short bullets — not a scenic tour.

### 4. Read the protocol (manually provided)

Read `protocol.py` if present, otherwise the protocol `.py` placed for this run.
Apply [references/protocol.md](references/protocol.md). If none exists, note
that and continue with logs + camera.

Then open Flex skills via `skill-context` to check the protocol against stable
procedural rules:

1. `opentrons-flex-protocol-authoring` first
2. Only nested skills the protocol actually uses
3. Extract **intended** deck/instrument/tip/liquid state for later reconciliation

### 5. Expected vs observed (mandatory when protocol and/or camera exist)

Do this **before** treating the logged error kind as the root cause. Keep it
general — reason about agreement and contradiction, do not hunt a preset fault.

Write a short three-column pass (bullets are enough):

| Lens | Source | Ask |
|---|---|---|
| **Intended** | Protocol `.py` (and Flex skills if needed) | What should be loaded, where, with which instrument/tip strategy? |
| **Claimed** | `run_log` / engine (load commands, failed command params) | What did software believe about location and the failing step? |
| **Observed** | `error.jpg` (and only then deeper logs) | What is actually visible on the deck at failure? |

Reasoning checks (answer each; mark **agree** / **disagree** / **unknown**):

1. **Independence** — Did you inventory the camera without assuming the log’s
   slot/labware story is physically true?
2. **Software ≠ physical** — Treat engine `load_*` / command locations as
   *claims*, not proof the item is seated there.
3. **Slot / item map** — For each load or locus relevant to the failure: does
   intended match claimed match observed? Note extras, empties, swaps, and
   occlusions explicitly.
4. **Command locus** — Is the gantry / visible labware consistent with where
   the failed command says it acted?
5. **Symptom vs setup** — If intended/claimed/observed disagree, prefer that
   contradiction as the leading root-cause hypothesis. The UI/engine error kind
   may only be the downstream symptom.
6. **Survival test** — A consumable/hardware/protocol-authoring explanation is
   allowed only after setup contradictions are ruled out, marked unknown
   (occluded), or shown irrelevant to this failure.

If protocol or camera is missing, say which lens is absent and continue with
the remaining two — do not invent the missing one.

### 6. UI-named error kind (`odd_console.log`)

```bash
rg -N '^[^,]*,ERROR,' odd_console.log \
  | rg -v 'status code 40[34]|Failed to load resource' \
  | tail -40

rg -N 'error kind |ERROR_RECOVERY|Exception|Error:' odd_console.log | tail -40
```

### 7. Protocol / engine truth (`api.log`)

```bash
rg -n 'Exception raised by protocol|StatusBarState\.ERROR_RECOVERY|ProtocolCommandFailedError|ExceptionInProtocolError|error_code=ErrorCodeField\(value=' api.log \
  | rg -v 'stop_requested' \
  | tail -50

sed -n 'L-30,L+50p' api.log
```

Reconcile exception type / protocol line / firmware code with the §5 map —
especially any disagree / unknown cells.

### 8. Deep dive only if needed

- **Hardware at time T:** `rg -n 'Mon DD HH:MM' serial.log | head -40`
- **HTTP faults:** `rg -n ' 422 | 500 ' server.log | tail -20`
- **App echo:** `rg -n 'Sentry|error kind' touchscreen.log | tail -20`

### 9. Root-cause report

```text
Error kind / code: <from this run — symptom candidate>
When: <timestamp>
Failed command: <commandType + key params>
Camera (error.jpg):
  - <independent deck inventory — or "no image">
Protocol (provided .py):
  - <intended slot/instrument/tip/liquid relevant to the failure>
  - <Flex-skill findings — or "no protocol source provided">
Reconciliation (intended / claimed / observed):
  - <each relevant load or locus: agree | disagree | unknown + one-line why>
  - <symptom vs setup: does the error kind survive the map?>
Evidence:
  - run_log: <…>
  - odd_console / touchscreen: <1 line>
  - api.log: <exception type + 1 line>
Root cause: <one clear statement; setup contradictions outrank symptom labels>
Recommended fix:
  - Prefer automated recovery: if a Protocol API edit or rearrange/repair
    protocol can absorb the fault (including camera-vs-protocol deck
    mismatches), open `protocol-agent` and call `protocol_agent` — do not
    default to human deck-reset steps
  - <UI recovery via playwright-cli if on-device taps are required>, and/or
  - <human/consumables steps only when no safe protocol change can help>
  - <when calling protocol_agent: include required change + Flex skills;
     do not edit .py yourself>
```

Stop mining once this template is filled **and** §5 is complete when those
artifacts exist. For on-device taps/confirms/retries, open `playwright-cli`
next — do not guess UI interactions here. When an automated protocol path
exists (patch loads/slots/commands to match the observed deck, or write a
gripper rearrange protocol), open `protocol-agent` and invoke `protocol_agent`
with a self-contained repair brief — do not patch the protocol source yourself
and do not stop at “ask a human to reseat the deck.”

## Anti-patterns

- `cat api.log`, `cat serial.log`, or pasting >100 log lines into the reply.
- Skipping `error.jpg` or `protocol.py` when they exist.
- Skipping expected-vs-observed reconciliation because the log “already named”
  an error kind.
- Equating software load/command locations with physical deck state.
- Reading the camera only to illustrate the logged symptom (instead of an
  independent inventory that can contradict it).
- Treating every `... stop_requested` firmware message as the root failure.
- Reading `serial.log` before you have a timestamp from api/odd/run_log.
- Special-casing one historical error kind, photo, or protocol layout.
- Inventing Protocol API / deck rules instead of opening Flex skills.
- Performing touchscreen actions without opening `playwright-cli`.
- Opening every Flex skill; open only those the protocol uses.
- Telling a human to reseat labware when `protocol_agent` could patch the
  protocol or write a rearrange protocol instead.
- Rewriting the protocol yourself when the fix is a protocol change — open
  `protocol-agent` and call `protocol_agent` instead.
