---
name: robot-log-triage
description: >
  Triage Opentrons robot failures from logs, the onboard error-camera still
  (error.jpg), protocol_intent.json, and the local protocol source (may be stale):
  locate the failing command, error kind/code, timestamp, physical deck
  evidence, and whether the protocol's intended deck/tips/liquids match reality
  — without loading multi-MB logs into context. Use for any robot run failure
  when analyzing logs/latest, error.jpg, and/or a provided protocol .py.
  MUST OPEN for diagnosis. Diagnose first: fill the intended/claimed/observed
  per-load map before opening Flex authoring. Then hand off: open
  error-recovery-fixit for in-run HTTP fixit recovery (`awaiting-recovery*`);
  open playwright-cli for on-device UI recovery; evaluate API legality with
  opentrons-flex-skills via skill-context only after that map (do not invent
  API rules). TEMPORARILY DISABLED: do not open protocol-agent or call
  protocol_agent — if a protocol edit would recover the run, describe it in
  Recommended fix only; do not rewrite the protocol yourself.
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
2. Prefer `grep` / `jq` / `tail` / `sed -n` over reading whole files. `rg` is
   **not installed** — use `grep` (`-E` for alternation, `-r` to recurse).
3. Cap expansions: `grep -n -C 20` or `sed -n 'START,ENDp'` — not hundreds of lines.
4. Ignore high-volume noise until a real signal is found (see references).
5. **Open `error.jpg` when present** ([references/error-image.md](references/error-image.md)).
6. **Read `protocol_intent.json` for intent**, and the local `.py` only as a
   possibly-stale working copy ([references/protocol.md](references/protocol.md)).
   Do **not** open Flex authoring skills until the expected-vs-observed map
   (workflow §5) has a verdict on every load relevant to the failure.
7. **Reconcile before diagnosing.** When protocol and/or camera exist, complete
   the expected-vs-observed check (workflow §5) before locking a root cause
   and before opening Flex authoring. Log/UI error kinds are symptom
   candidates, not ground truth for physical setup.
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
| 3 | `protocol_intent.json` | **Authoritative intent**: resolved `load*` slots + nozzle config for the protocol the robot actually ran, with `protocol_id` / `created_at` |
| 3 | local protocol `.py` | Working copy — may be stale or already patched by a prior loop iteration. Reconcile against `protocol_intent.json` before using as intent |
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

jq '[.labware[]? | {loadName, slot:(.location.slotName // .location)}]' run_log.json

jq '[.commands[]? | select(.commandType|test("^load")) | {commandType,status,loadName:(.params.loadName // .params.pipetteName), slot:(.params.location.slotName // .params.location)}]' run_log.json
```

If `commands` is empty / status `idle`, fall through to odd_console / api.log.
Record **claimed** slots from `labware[]` / `load*` commands — these are
software claims, not camera observations.

### 3. View the error image (`error.jpg`)

Read/open the image; apply [references/error-image.md](references/error-image.md).
Inventory the deck **independently of the log narrative** first (what is where,
gantry pose, seating, occlusions). Short bullets — not a scenic tour.

### 4. Read the protocol (intent + local copy)

Read `protocol_intent.json` for **intended** state — resolved `load*` slots,
instrument, and `configureNozzleLayout` for the protocol the robot actually
ran. Then read the local `.py` (`protocol.py` if present, otherwise the `.py`
placed for this run) and apply [references/protocol.md](references/protocol.md).

Diff the two. If they disagree, the local `.py` is **undeployed** — a prior
loop iteration may have written it. Note it as a stale artifact and keep
`protocol_intent.json` as intent. If `protocol_intent.json` is missing, say so
and fall back to `run_log` claimed slots.

Keep deck slots, well names, and nozzle `start` / `primaryNozzle` values as
*separate* fields — they are not interchangeable.

Do **not** open Flex authoring skills in this step.

### 5. Expected vs observed (mandatory when protocol and/or camera exist)

Do this **before** treating the logged error kind as the root cause **and
before** opening Flex authoring. Keep it general — reason about agreement
and contradiction, do not hunt a preset fault.

Write a **per-load table** (not a prose merge). One row per `load_labware` /
`load_module` and per failed-command labware:

```text
load: <loadName or id>
  intended: <Flex slot from protocol source>
  claimed:  <Flex slot from run_log labware[] / load*>
  observed: <Flex slot or region from error.jpg, or unknown>
  item:     <tip rack / reservoir / plate / module / empty / unknown>
  verdict:  agree | disagree | unknown
```

| Lens | Source | Ask |
|---|---|---|
| **Intended** | `protocol_intent.json` | What should be loaded, in which Flex slot, with which instrument/tip strategy? |
| **Claimed** | `run_log` / engine | What did software believe about location and the failing step? |
| **Observed** | `error.jpg` (independent inventory) | What is actually visible on the deck at failure? |

Verdict rules:

- Fill **observed** from the camera inventory *before* looking at `claimed`.
  Never copy `run_log` `slotName` into the camera column.
- **disagree** if any two filled lenses name a different Flex cell, a
  different item in the same cell, or an extra/missing item. A camera region
  that is a different column or a different front/back row than `intended`
  is **disagree**, even when `claimed` matches that region.
- A vague “column N” camera note is **not** agreement with an engine slot
  that happens to sit in column N.
- **Staleness check before any verdict:** if the local `.py` disagrees with
  `protocol_intent.json`, the local file is undeployed. Record it as a
  stale-artifact note and fill `intended` from `protocol_intent.json` — a
  stale local file is **not** a slot disagree and must not be repaired as one.
- `intended` ≠ `claimed` is **disagree** (authoritative intent vs what ran).
- **unknown** only for occlusion / unlabeled region — not a way to skip the
  row.
- Well / nozzle / `start` values belong on a *separate* line from deck slots.
  Do not use them to declare the slot row “agree.”

Reasoning checks (answer each):

1. **Independence** — Did you inventory the camera without assuming the log’s
   slot/labware story is physically true?
2. **Software ≠ physical** — Treat engine `load_*` / command locations as
   *claims*, not proof the item is seated there.
3. **Slot / item map** — Every row above has a verdict. Note extras, empties,
   swaps, and occlusions explicitly.
4. **Command locus** — Is the gantry / visible labware consistent with where
   the failed command says it acted?
5. **Symptom vs setup** — If any row is **disagree**, that contradiction is
   the leading root-cause hypothesis. The UI/engine error kind may only be
   the downstream symptom.
6. **Survival test** — A consumable/hardware/protocol-authoring explanation
   (including tip/nozzle/API patterns) is allowed only after every slot/item
   disagree is ruled out, marked unknown (occluded), or shown irrelevant to
   this failure. An API pattern must not close an open slot/item disagree.
7. **No manufactured disagree** — if every row agrees once the staleness check
   is applied, the logged error kind *is* the root cause. Diagnose it on its
   own terms; do not invent a layout fault to satisfy this section. Inspect
   the labware the failing command actually touched, at the well/column it
   touched, in `error.jpg` — never dismiss it as unrelated.

If protocol or camera is missing, say which lens is absent and continue with
the remaining two — do not invent the missing one.

### 6. Flex protocol evaluation (only after §5)

Open Flex skills via `skill-context` **only after** §5 has a verdict on every
relevant row:

1. `opentrons-flex-protocol-authoring` first
2. Only nested skills the protocol actually uses
3. Use them to check API/procedural legality — not to replace the §5 map

If §5 still has a slot/item **disagree**, the repair path is that
contradiction (patch loads/slots to match observed, or a rearrange protocol).
Do not switch to a different authoring change because a Flex skill example
looks similar to the logged well or error kind.

### 7. UI-named error kind (`odd_console.log`)

```bash
grep -h '^[^,]*,ERROR,' odd_console.log \
  | grep -vE 'status code 40[34]|Failed to load resource' \
  | tail -40

grep -hE 'error kind |ERROR_RECOVERY|Exception|Error:' odd_console.log | tail -40
```

### 8. Protocol / engine truth (`api.log`)

```bash
grep -nE 'Exception raised by protocol|StatusBarState\.ERROR_RECOVERY|ProtocolCommandFailedError|ExceptionInProtocolError|command\.[A-Z_]+:|error_code=ErrorCodeField\(value=' api.log \
  | grep -v 'stop_requested' \
  | tail -50

sed -n 'L-30,L+50p' api.log
```

Reconcile exception type / protocol line / firmware code with the §5 map —
especially any disagree / unknown cells.

### 9. Deep dive only if needed

- **Hardware at time T:** `grep -n 'Mon DD HH:MM' serial.log | head -40`
- **HTTP faults:** `grep -nE ' 422 | 500 ' server.log | tail -20`
- **App echo:** `grep -nE 'Sentry|error kind' touchscreen.log | tail -20`

### 10. Root-cause report

```text
Error kind / code: <from this run — symptom candidate>
When: <timestamp>
Failed command: <commandType + key params>
Camera (error.jpg):
  - <independent deck inventory — or "no image">
Protocol:
  - <intended slot/instrument/nozzle from protocol_intent.json>
  - <local .py: matches / STALE (how it differs) — a note, not a disagree>
  - <Flex-skill findings — or "no protocol source provided">
Reconciliation (copy the §5 per-load table; do not summarize it away):
  - <each load: intended / claimed / observed / verdict>
  - <symptom vs setup: does the error kind survive the map?>
  - <if no disagree survives, the logged error kind IS the root cause>
  - Flex-skill findings only after the table; they must not override a disagree
Evidence:
  - run_log: <…>
  - odd_console / touchscreen: <1 line>
  - api.log: <exception type + 1 line>
Root cause: <one clear statement; setup contradictions outrank symptom labels>
Recommended fix:
  - Prefer automated recovery when possible. **TEMPORARILY DISABLED:** do not
    open `protocol-agent` or call `protocol_agent`; if a Protocol API edit or
    rearrange/repair protocol would absorb the fault, describe that change in
    Recommended fix only — do not edit `.py` yourself
  # TEMPORARILY DISABLED — re-enable protocol agent later:
  # - Prefer automated recovery: if a Protocol API edit or rearrange/repair
  #   protocol can absorb the fault (including camera-vs-protocol deck
  #   mismatches), open `protocol-agent` and call `protocol_agent` — do not
  #   default to human deck-reset steps
  - <If the run is still in `awaiting-recovery*` and fixit motion/resume can
    continue the same run without a protocol rewrite, open
    `error-recovery-fixit`>, and/or
  - <UI recovery via playwright-cli if on-device taps are required>, and/or
  - <human/consumables steps only when no safe automated path can help>
  # - <when calling protocol_agent: include required change + Flex skills;
  #    do not edit .py yourself>
```

Stop mining once this template is filled **and** §5 is complete when those
artifacts exist. For on-device taps/confirms/retries, open `playwright-cli`
next — do not guess UI interactions here. When the run is still in
`awaiting-recovery*` and HTTP fixit commands can recover it (home, gripper/
stacker, resume), open `error-recovery-fixit`.

**Protocol agent temporarily disabled:** If an automated protocol path would
exist (patch loads/slots/commands to match the observed deck, or write a
gripper rearrange protocol), describe the required change in Recommended fix
— do **not** open `protocol-agent`, call `protocol_agent`, or patch the
protocol source yourself.

# TEMPORARILY DISABLED — re-enable protocol agent later:
# The `protocol_agent` brief must include the per-load table; the required
# change must resolve every slot/item **disagree**. When an automated protocol
# path exists (patch loads/slots/commands to match the observed deck, or write
# a gripper rearrange protocol), open `protocol-agent` and invoke
# `protocol_agent` with a self-contained repair brief — do not patch the
# protocol source yourself and do not stop at “ask a human to reseat the deck.”

## Anti-patterns

- `cat api.log`, `cat serial.log`, or pasting >100 log lines into the reply.
- Skipping `error.jpg` or `protocol.py` when they exist.
- Skipping expected-vs-observed reconciliation because the log “already named”
  an error kind.
- Opening Flex authoring skills before the §5 per-load table has a verdict
  on every relevant load.
- Equating software load/command locations with physical deck state.
- Copying `run_log` `slotName` into the camera inventory, or treating a
  “column N” camera note as agreement with an engine slot in that column.
- Using a tip/nozzle/API pattern to close an open slot/item **disagree**.
- Treating a stale local `.py` as intent, or reporting its divergence from
  `protocol_intent.json` as a deck **disagree** to be repaired.
- Manufacturing a layout fault when every row agrees, instead of diagnosing
  the logged error kind.
- Dismissing the labware the failing command touched as "not part of this
  workflow" without inspecting it in `error.jpg`.
- Skipping `scripts/summarize_logs.py` and then never grepping `api.log` /
  `odd_console.log` at all.
- Conflating deck-slot names with well names or nozzle `start` values.
- Reading the camera only to illustrate the logged symptom (instead of an
  independent inventory that can contradict it).
- Treating every `... stop_requested` firmware message as the root failure.
- Reading `serial.log` before you have a timestamp from api/odd/run_log.
- Special-casing one historical error kind, photo, or protocol layout.
- Inventing Protocol API / deck rules instead of opening Flex skills.
- Performing touchscreen actions without opening `playwright-cli`.
- Opening every Flex skill; open only those the protocol uses.
- Rewriting the protocol yourself (protocol agent is also temporarily disabled —
  describe the needed edit in Recommended fix only).
# TEMPORARILY DISABLED — re-enable protocol agent later:
# - Telling a human to reseat labware when `protocol_agent` could patch the
#   protocol or write a rearrange protocol instead.
# - Rewriting the protocol yourself when the fix is a protocol change — open
#   `protocol-agent` and call `protocol_agent` instead.
