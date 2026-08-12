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
3. **`run_log.json`** — if failed commands/errors exist, that is primary; if
   idle/empty, do not invent a failure from it.
4. **`error.jpg`** — open the still; short physical checklist. See
   `references/error-image.md`. Layouts differ every run.
5. **Protocol `.py`** — read the provided source; evaluate with Flex skills.
   See `references/protocol.md`. Contents differ every run.
6. **`odd_console` / `touchscreen`** — unique `error kind …` (or equivalent) values.
7. **`api.log`** — filter out `stop_requested`; expand **one** window; reconcile
   with image + protocol.
8. **`serial.log`** — only with a timestamp from step 7, and only if firmware
   detail is still missing.
9. **Root cause** — fill the diagnosis template from `SKILL.md`. Prefer a clear
   fix recommendation over UI automation unless taps were requested.

## What “good” looks like

A good pass ends with root cause (kind/code, time, camera, protocol findings,
2–3 log evidence lines) and a concrete recommended fix. Use
`opentrons-flex-skills` when evaluating or changing the protocol. Open
`playwright-cli` only if on-device action was explicitly requested.

## What not to do (on any bundle)

- Paste hundreds of `stop_requested` lines
- Full-read `serial.log` looking for the word “error”
- Assume the sample’s error kind, deck photo, or protocol layout will recur
- Skip `error.jpg` or `protocol.py` when present
- Drive the touchscreen during root-cause-only work
- Edit or judge a protocol from memory instead of Flex authoring skills
