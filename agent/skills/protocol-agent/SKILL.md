---
name: protocol-agent
description: >
  Handoff to the Protocol agent tool to build or modify a Flex protocol when
  root-cause diagnosis shows the failure requires a protocol change. Use after
  robot-log-triage (and optional Flex review) concludes the fix is in the
  Protocol API source — wrong slots, tip strategy, liquid handling, module
  sequence, gripper moves, etc. SKIP when the fix is setup/consumables only,
  UI recovery only, diagnosis is incomplete, or the protocol does not need to
  change. Error agent must not rewrite protocol.py itself — call Protocol agent.
  Protocol agent (when invoked): open opentrons-flex-skills via skill-context
  and write/patch the protocol; do not drive the ODD.
---

# Protocol Agent — Tool Handoff

Two roles share this skill:

| Who | Job |
|---|---|
| **Error agent** (main) | Diagnose. Call the **Protocol agent** tool only when the protocol must change. |
| **Protocol agent** (tool) | Build or modify the protocol using `opentrons-flex-skills`. Never drive the ODD. |

The Error agent remains the owner of root-cause reporting. Protocol writes go
through the Protocol agent tool.

## Error agent — when to call

Call **only if all** are true:

1. Diagnosis is complete (`robot-log-triage`: logs + `error.jpg` + protocol reconciliation).
2. Root cause requires changing the Protocol API source (not only reseating labware, replacing tips, or tapping the ODD).
3. A protocol `.py` exists to patch, or a new draft is required to replace a broken one.

### Do **not** call when

- Fix is physical setup / consumables / human recovery only
- Fix is UI recovery only (`playwright-cli`)
- Diagnosis is incomplete, contradictory, or the protocol is not implicated
- You only need to *evaluate* the protocol for diagnosis — open Flex skills yourself for review; do not invoke Protocol agent just to read

### How to call

Invoke the **Protocol agent** tool with a self-contained brief (no assumed prior context):

```text
Root cause: <one clear statement>
Failed command: <commandType + key params>
Evidence:
  - logs: <error kind/code + 1-line support>
  - error.jpg: <relevant deck observation>
  - protocol: <intended vs claimed vs observed contradiction>
Required protocol change: <concrete edit — what to change and why>
Protocol path: <protocol.py or the provided .py>
Flex skills that apply: <e.g. flex-deck-conventions, flex-tip-management>
Constraints: Do not attach to CDP or drive the ODD. Use skill-context →
opentrons-flex-skills to write or modify the protocol. Prefer minimal patch
over full rewrite. Return the edited file path and a short change summary.
```

### After the handoff

1. Fold the Protocol agent result into your diagnosis under **Recommended fix**.
2. Do **not** re-author or overwrite the protocol yourself.
3. If no edit was produced, say so and keep the diagnosis + non-protocol recovery steps.

## Protocol agent — when you are invoked

You receive a diagnosis brief from the Error agent. Your job is to **write or
modify** the protocol to address that fault — not to re-diagnose from scratch
and not to operate the touchscreen.

### Workflow

1. Open `.agents/skill-context/SKILL.md` first.
2. Read the target protocol (prefer `protocol.py`, else the path in the brief).
3. Open Flex skills via `skill-context`:
   - **MUST OPEN** `opentrons-flex-protocol-authoring` first
   - Then only nested skills under `.agents/opentrons-flex-skills/` that match
     the required change (deck, tips, liquid handling, modules, moves, …)
   - Open `flex-protocol-simulation` **last** if you produce a draft and need
     the analysis/repair contract
4. Apply a **minimal** patch that fixes the stated root cause. Do not invent
   Protocol API rules from memory — follow the Flex skills.
5. Do **not** attach to CDP, open `playwright-cli`, or tap the ODD.
6. Return:
   - path of the edited (or new) protocol file
   - short summary of what changed and why
   - any residual risks / unverified status (analysis is host-owned)

### Anti-patterns (Protocol agent)

- Rewriting the whole protocol when a local edit suffices
- Opening every Flex skill "just in case"
- Claiming the protocol is verified without a host analysis `result == "ok"`
- Driving the ODD or re-running full log triage unless the brief is missing critical file paths

## Anti-patterns (Error agent)

- Calling Protocol agent before diagnosis is done
- Calling Protocol agent for setup-only or UI-only fixes
- Editing `protocol.py` directly instead of handing off
- Opening Flex authoring skills to *write* a fix yourself (review for diagnosis is fine; writes go to Protocol agent)
