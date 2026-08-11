---
name: flex-protocol-simulation
description: >
  Host verification gate for Flex protocols: static validators then Protocol Analysis API;
  repair from returned diagnostics until analysis is clean. Sandbox may run
  opentrons_simulate as an optional self-check only — preferred verification is the
  host Analysis API, which alone certifies.
  OPEN LAST after a draft exists, when you need the repair/analysis contract.
  SKIP during early technique research — do not spend skill budget here before drafting.
---

# Flex Protocol Analysis — Required for Every Script

**Every protocol must return `result == "ok"` from the Protocol Analysis API before
the product may mark it verified.** Static validators run first, but they cannot
fully detect runtime API errors, slot conflicts, labware problems, or tip-tracking
bugs. The remote analysis gate is non-negotiable and is the preferred / authoritative
product verification.

## Your role in the gate

When the product sandbox is available you may run shell/Python and optional
`opentrons_simulate /workspace/run/protocol.py` as a **fast self-check** while
drafting. That local check never certifies output and must not be described as
product verification. You cannot call the Protocol Analysis API yourself.

1. **Write or repair** the protocol source (sandbox: `/workspace/run/protocol.py`).
2. **Optional:** local `opentrons_simulate` for a quick self-check only.
3. **Return the source to the host pipeline.** The pipeline runs deterministic static
   validators and, only if they pass, submits it to the Protocol Analysis API.
4. **Read the diagnostics supplied by the pipeline.** Correct the reported issue
   without weakening safety checks or inventing identifiers.
5. **Repeat when asked** until the pipeline reports a clean analysis.
6. **Treat verification status as pipeline-owned.** Only the pipeline may label the
   protocol verified after `result == "ok"`. If no analysis result was supplied,
   describe the protocol as unverified.

Never substitute a syntax-only result, reasoning about the code, or a local
`opentrons_simulate` pass for the Protocol Analysis API result.

## What happens outside the model

The host verification layer:

1. runs AST, catalog, deck-slot, and other deterministic validators;
2. uploads the protocol to `POST /protocols/upload`;
3. polls `GET /protocols/{job_id}/status/poll`; and
4. fetches `GET /protocols/{job_id}/analysis`.

The full `opentrons_analysis` payload contains commands and structured errors used
by the repair loop and UI. A terminal job status alone is not proof of success:
the returned analysis must have `result == "ok"`. Transport errors, timeouts, and
missing analysis data are verification failures, not clean passes.

## What protocol analysis catches (that static checks can miss)

- **Slot conflicts** — two objects in one slot, or labware in D3 with a waste chute
  (`IncompatibleAddressableAreaError`).
- **Invalid labware names** — misspelled/nonexistent strings that pass syntax but
  fail at runtime (`LabwareNotFoundError`).
- **Module/labware incompatibilities** — e.g. a plate loaded directly on a module
  that requires an adapter.
- **Pipette configuration errors** — wrong mount, wrong instrument name, nozzle
  layout issues (`PipetteNotAttachedError`).
- **Tip-tracking failures** — running out of tips (`OutOfTipsError`), reusing a used
  position, conflicting rack assignments between modes.
- **Volume/capacity errors** — aspirating more than a tip holds, dispensing past a
  well's capacity.
- **Gripper move conflicts** — moving to an occupied slot or through an obstructed path.
- **API-version mismatches** — using features newer than the declared `apiLevel`.

## Reading an analysis result

- **Clean:** `result == "ok"` and no analysis errors. The pipeline may mark the
  protocol verified.
- **Protocol failure:** use each structured error's type and detail to repair the
  source, then return the complete revised protocol for another pipeline attempt.
- **Parameter value required:** provide or correct the required runtime-parameter
  defaults when the request and API permit it; otherwise report the missing input.
- **API/transport failure:** do not modify protocol behavior merely to address an
  infrastructure error. Leave the protocol unverified and report the gate failure.

## Debugging

When analysis returns protocol errors, use `references/debugging-checklist.md` as a
catalog of common causes: slot conflicts, tip collisions, labware names, API
version, module state, volume mode, gripper clearance, plate-capacity overflow,
occupied-slot swaps, reserve-rack availability, and uncommon or unavailable
labware. Apply only checks relevant to the returned diagnostics; do not claim to
have executed the checklist's local commands.

## One thing protocol analysis may not catch

**Plate-capacity overflow.** Manually trace cumulative volume through each step —
e.g. size-selection supernatant + a second bead addition = 160 µL, which exceeds a
100 µL plate. Use the 200 µL full-skirt plate and check the worst-case well total by
hand.
