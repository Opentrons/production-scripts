# Method walkthrough (sample bundle)

This file shows the **triage method** on one real zip under `examples/`. The
robot name, timestamps, and error kinds in that zip are **not** part of the
skill contract — your next bundle will differ. Copy the *steps*, not the
verdict.

## Why keep a sample

- Same file set and approximate sizes you will see in production pulls
- Demonstrates empty/idle `run_log.json` (common) and how to fall through
- Demonstrates noise (`stop_requested`, HTTP 403/404) vs signal classes

Unzip only if you need to practice commands:

```bash
unzip -l robot-log-triage/examples/*.zip
unzip -o robot-log-triage/examples/<that-zip> -d /tmp/robot-logs-sample
python3 robot-log-triage/scripts/summarize_logs.py /tmp/robot-logs-sample
```

## Method (apply identically to any pull)

1. **Inventory** — note which files exist and sizes; never open the largest first.
   Check for `error.jpg` and a manually provided protocol (prefer `protocol.py`).
2. **Summarizer** — read kind tallies + a few sample hits; ignore repetition.
   Treat kinds as **symptom candidates**, not the diagnosis.
3. **`run_log.json`** — if failed commands/errors exist, that is primary; if
   idle/empty, do not invent a failure from it. Record **claimed** locations.
4. **`error.jpg`** — open the still; independent deck inventory first. See
   `references/error-image.md`. Layouts differ every run.
5. **Protocol `.py`** — read the provided source; extract **intended** loads
   and slots from `load_*` calls (resolve maps/constants). Do **not** open
   Flex authoring yet. See `references/protocol.md`.
6. **Expected vs observed** — mandatory per-load intended / claimed /
   observed table (see `SKILL.md` §5) before locking root cause and before
   Flex authoring.
7. **Flex protocol evaluation** — only after step 6; API legality only; must
   not override a slot/item disagree.
8. **`odd_console` / `touchscreen`** — unique `error kind …` (or equivalent) values.
9. **`api.log`** — filter out `stop_requested`; expand **one** window; reconcile
   with the §5 map.
10. **`serial.log`** — only with a timestamp from step 9, and only if firmware
    detail is still missing.
11. **Root cause** — fill the diagnosis template from `SKILL.md`. Setup
    contradictions outrank symptom labels. Then hand off: `playwright-cli`
    for on-screen recovery, and/or `error-recovery-fixit` for in-run HTTP
    fixits. (**`protocol_agent` temporarily disabled** — describe protocol
    edits in Recommended fix only.)

## What “good” looks like

A good pass ends with root cause (kind/code, time, camera, protocol findings,
**reconciliation**, 2–3 log evidence lines) and a concrete recommended fix. Use
`opentrons-flex-skills` when evaluating or changing the protocol. Open
`playwright-cli` when the fix requires on-device taps/confirms/retries.

## What not to do (on any bundle)

- Paste hundreds of `stop_requested` lines
- Full-read `serial.log` looking for the word “error”
- Assume the sample’s error kind, deck photo, or protocol layout will recur
- Skip `error.jpg` or `protocol.py` when present
- Skip expected-vs-observed because the log already named an error kind
- Equate software load locations with physical deck state
- Open Flex authoring before the per-load table is filled
- Copy run_log slot names into the camera inventory
- Drive the touchscreen without opening `playwright-cli`
- Edit or judge a protocol from memory instead of Flex authoring skills
  (and only after the deck map)
