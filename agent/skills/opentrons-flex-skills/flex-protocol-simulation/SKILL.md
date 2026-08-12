---
name: flex-protocol-simulation
description: >
  Call the `analysis` tool after every create/modify. If it returns ok, stop.
  If not-ok, query opentrons_analysis.json efficiently, repair, re-call.
  OPEN LAST after a draft exists. SKIP during early technique research.
---

# Flex Protocol Analysis — Required for Every Script

**Every protocol must get `analysis` → `ok` before it may be marked verified.**

## Gate

1. Write or repair the protocol.
2. **MUST call `analysis`** with the protocol path after every create/modify.
3. Read the tool return:
   - **`ok`** — verified. Do not open analysis files. Done.
   - **`not-ok`** — open `opentrons_analysis.json` and repair, then re-call
     `analysis`. Repeat until `ok`.
4. Never claim verified without a tool return of `ok`.

Local `opentrons_simulate` is optional self-check only; it does not certify.

## On `not-ok`: read efficiently

`opentrons_analysis.json` is large (~tens of KB+). Do **not** cat or open the
whole file. Pull `result` and `errors` only:

```bash
python -c "import json; d=json.load(open('opentrons_analysis.json')); print(d['result']); print(json.dumps([{'errorType':e.get('errorType'),'detail':e.get('detail')} for e in d.get('errors',[])], indent=2))"
```

Repair from those `errorType` / `detail` lines (and nested `wrappedErrors` if
needed). Use `references/debugging-checklist.md` only for matching causes.
Re-call `analysis` after each repair.

## What analysis catches (static checks miss)

- Slot conflicts, invalid labware names, module/labware incompatibilities
- Pipette / nozzle layout errors, tip-tracking failures, volume/capacity errors
- Gripper move conflicts, API-version mismatches

## One thing analysis may not catch

**Plate-capacity overflow.** Trace cumulative well volume by hand.
