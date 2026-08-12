---
name: protocol-agent
description: >
  Handoff to the protocol_agent tool to build or modify a Flex protocol when
  root-cause diagnosis shows an automated protocol fix can recover the run —
  including deck/layout mismatches vs error.jpg, wrong slots, tip strategy,
  liquid handling, module sequence, gripper rearrange moves, etc. Prefer
  protocol repair over asking a human to reseat the deck. SKIP only when the
  fix is UI recovery only, diagnosis is incomplete, or no Protocol API change
  could help (e.g. truly missing/broken consumables with no alternate on deck).
  Error agent must not rewrite protocol.py itself — call protocol_agent.
  Protocol agent (when invoked): open opentrons-flex-skills via skill-context
  and write/patch the protocol; do not drive the ODD.
---

# Protocol Agent — Tool Handoff

Two roles share this skill:

| Who | Job |
|---|---|
| **Error agent** (main) | Diagnose. Call `protocol_agent` whenever an automated protocol fix can recover the run. |
| **Protocol agent** (tool) | Build or modify the protocol using `opentrons-flex-skills`. Never drive the ODD. |

The Error agent remains the owner of root-cause reporting. Protocol writes go
through the `protocol_agent` tool.

## Loop goal

Keep humans out of the recovery loop. Deck mismatches, wrong tip columns,
slot/load contradictions, and similar failures are **protocol problems** when
a Protocol API edit (or a rearrange/repair protocol) can absorb them — not
"ask a human to reset the deck."

## Error agent — when to call

Call **if all** are true:

1. Diagnosis is complete (`robot-log-triage`: logs + `error.jpg` + protocol reconciliation).
2. An automated Protocol API change can recover the run — including cases that
   look like "setup wrong" when the camera deck differs from protocol loads.
3. A protocol `.py` exists to patch, or a new draft / companion rearrange
   protocol is required.

Valid repair shapes for `protocol_agent`:

- Patch the failing protocol so loads/slots/commands match the physical deck
- Write a new/companion protocol that gripper-moves labware into the order the
  original expects, then continues the work

### Do **not** call when

- Fix is UI recovery only (`playwright-cli`)
- Diagnosis is incomplete, contradictory, or no protocol change could help
  (truly missing/broken consumables with no alternate on deck)
- You only need to *evaluate* the protocol for diagnosis — open Flex skills
  yourself for review; do not invoke `protocol_agent` just to read

Do **not** skip `protocol_agent` merely because the failure looks like a
human setup error.

### How to call

Invoke the function tool named `protocol_agent` with a self-contained brief
(no assumed prior context). Narrating a handoff is not enough — call the tool
and wait for its result:

```text
Root cause: <one clear statement>
Failed command: <commandType + key params>
Evidence:
  - logs: <error kind/code + 1-line support>
  - error.jpg: <relevant deck observation>
  - protocol: <intended vs claimed vs observed contradiction>
Required protocol change: <concrete edit OR rearrange protocol — what/why>
Protocol path: <protocol.py or the provided .py>
Flex skills that apply: <e.g. flex-deck-conventions, flex-tip-management, flex-move-labware>
Constraints: Do not attach to CDP or drive the ODD. Prefer an automated
protocol fix over human deck reset. Use skill-context →
opentrons-flex-skills to write or modify. Prefer minimal patch; write a
rearrange/repair protocol when that is the cleanest no-human fix. Return
the edited file path and a short change summary.
```

### After the handoff

1. Fold the Protocol agent result into your diagnosis under **Recommended fix**.
2. Do **not** re-author or overwrite the protocol yourself.
3. If no edit was produced, say so; only then list residual human steps that
   truly cannot be automated.

## Protocol agent — when you are invoked

You receive a diagnosis brief from the Error agent. Your job is to **write or
modify** the protocol so recovery continues without a human reseating the deck
— not to re-diagnose from scratch and not to operate the touchscreen.

### Workflow

1. Open `.agents/skill-context/SKILL.md` first.
2. Read the target protocol (prefer `protocol.py`, else the path in the brief).
3. Open Flex skills via `skill-context`:
   - **MUST OPEN** `opentrons-flex-protocol-authoring` first
   - Then only nested skills under `.agents/opentrons-flex-skills/` that match
     the required change (deck, tips, liquid handling, modules, moves, …)
   - Open `flex-protocol-simulation` **last** for the analysis/repair contract
4. Apply a **minimal** patch that fixes the stated root cause, or author a
   rearrange/repair protocol when matching the observed deck / moving labware
   is cleaner. Do not invent Protocol API rules from memory — follow the Flex
   skills.
5. **Analysis gate (mandatory):** After every create or modify, **invoke the
   function tool named `analysis`** with the protocol path.
   - If it returns `ok` — verified; do not open analysis files.
   - If it returns `not-ok` — query `opentrons_analysis.json` with efficient
     commands (do not cat the whole file), repair, re-call `analysis`.
   Narrating analysis without calling the tool is not allowed.
6. Do **not** attach to CDP, open `playwright-cli`, or tap the ODD.
7. Return:
   - path of the edited (or new) protocol file
   - short summary of what changed and why
   - latest `analysis` return (`ok` / `not-ok`)

### Anti-patterns (Protocol agent)

- Rewriting the whole protocol when a local edit suffices
- Opening every Flex skill "just in case"
- Finishing without calling `analysis` after a protocol create/modify
- Claiming the protocol is verified without `opentrons_result == "ok"`
- Driving the ODD or re-running full log triage unless the brief is missing critical file paths
- Leaving an automatable deck mismatch for a human to fix by hand

## Anti-patterns (Error agent)

- Calling `protocol_agent` before diagnosis is done
- Skipping `protocol_agent` for deck/setup mismatches that a protocol edit or
  rearrange protocol could fix, then telling a human to reseat labware
- Editing `protocol.py` directly instead of handing off
- Opening Flex authoring skills to *write* a fix yourself (review for diagnosis is fine; writes go to Protocol agent)
