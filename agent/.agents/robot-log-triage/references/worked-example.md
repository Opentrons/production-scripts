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
   Check for `error.jpg` (often outside the zip, in the sandbox CWD).
2. **Summarizer** — read kind tallies + a few sample hits; ignore repetition.
3. **`run_log.json`** — if failed commands/errors exist, that is primary; if
   idle/empty, do not invent a failure from it.
4. **`error.jpg`** — open the still; short physical checklist (gantry, labware,
   tips, match to failed command). See `references/error-image.md`. Layouts
   differ every run — do not reuse a prior photo’s conclusions.
5. **`odd_console` / `touchscreen`** — unique `error kind …` (or equivalent) values.
6. **`api.log`** — filter out `stop_requested`; find `ERROR_RECOVERY` and/or
   `Exception raised by protocol`; expand **one** window; reconcile with the image.
7. **`serial.log`** — only with a timestamp from step 6, and only if firmware
   detail is still missing.
8. **Handoff** — write the short diagnosis template from `SKILL.md`. UI recovery
   → `playwright-cli`. Protocol/deck fix → Flex skills via `skill-context`.

## What “good” looks like

A good pass ends with a short diagnosis (kind/code, time, camera bullets, 2–3
log evidence lines) and an explicit next step: `playwright-cli` for on-device
actions and/or `opentrons-flex-skills` when the remediation is a protocol change.

## What not to do (on any bundle)

- Paste hundreds of `stop_requested` lines
- Full-read `serial.log` looking for the word “error”
- Assume the sample’s error kind or deck photo layout will recur
- Skip `error.jpg` when present
- Drive the touchscreen without `playwright-cli`
- Edit a protocol from memory instead of opening Flex authoring skills
