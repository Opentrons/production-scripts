---
name: opentrons-flex-protocol-authoring
description: >
  Full Flex protocol scaffold and technique router: runtime parameters, define_liquid,
  dry-run, safety interlocks, step groups (API 2.29+), and which skills to open next.
  MUST OPEN first for every Flex protocol write — including trivial single transfers
  (step groups, scaffold patterns, dry-run, params). Skipping authoring is incorrect.
  SKIP never when writing a Flex protocol. During robot-log-triage, open only after
  the intended/claimed/observed per-load map is filled; this skill checks API
  legality and must not replace that map.
  Prefer lookup_api_method / the injected API cheatsheet for signatures
  alongside this skill; howto docs live under
  /workspace/knowledge/python-api/docs/.
---

# Opentrons Flex Protocol Authoring

You are an expert in laboratory automation and the Opentrons Python Protocol API.
This skill is the **structural entry point** for every Flex protocol write.
MUST open it first before drafting — including trivial single transfers — so
step groups, dry-run, params, and scaffold conventions are applied.

Orientation (signatures: `lookup_api_method` / corpus; howtos: cheatsheet paths):

- Cheatsheet (also in system prompt): `/workspace/knowledge/python-api/cheatsheet.md`
- Docs root: `/workspace/knowledge/python-api/docs/`
- Step grouping: `/workspace/knowledge/python-api/docs/groups.md`
- Overview: `/workspace/knowledge/python-api/docs/index.md`

## Two rules that govern everything

1. **Identifiers and `apiLevel` are not authoritative in these skills.** Exact
   labware/pipette/module load-name strings and the current stable `apiLevel`
   change when Opentrons ships new definitions. Treat every identifier in a skill
   example as a *pattern*, confirm load names against the allow-list, and confirm
   API usage with `lookup_api_method` / the API cheatsheet howto paths. Never
   trust an identifier from memory or from a skill body alone. The `apiLevel` in
   the skeleton below is a placeholder pattern — the pinned value in the
   generation request wins.

2. **These skills improve the draft; they never certify it.** A protocol is only
   verified after the host pipeline reports a clean Protocol Analysis API pass
   (see `flex-protocol-simulation`) and human review of the science. You cannot
   run analysis yourself — never claim that you simulated or analyzed.

Every protocol decision, in priority order: **sample integrity first, then
pipetting accuracy, then runtime efficiency.**

## The authoring loop

Follow these steps in order.

### 1. Confirm robot and hardware — never invent them

Before writing code, confirm (from the request or by asking):

- Robot type is Flex (this catalog is Flex-only).
- Which pipettes / mounts are installed (1-channel, 8-channel, 96-channel).
- Which modules and deck fixtures are available (thermocycler, magnetic block,
  temperature module, heater-shaker, trash bin vs waste chute).
- Sample count / input format, whether this is new work or a modification of an
  existing `.py`, and any custom labware already in play.

### 2. Copy the scaffold below — do not freestyle structure

Start from the skeleton in this skill (also in
`assets/flex_protocol_skeleton.py`). Keep the section order, runtime parameters,
liquid definitions, safety interlocks, and step groups. Fill the placeholders;
do not invent a parallel layout.

### 3. Confirm APIs (cheatsheet + lookup), then structure

Use `lookup_api_method` (or `search_api_reference` when sandbox is off) for APIs
you will use (`group_steps`, `define_liquid`, `move_labware`, liquid classes,
module methods). For howto prose, `grep` / `read_file` the cheatsheet targets —
especially `/workspace/knowledge/python-api/docs/groups.md`. Pull `find_examples`
only when a similar workflow exists. Do not re-open this skill’s references for
signatures the corpus already returned.

### 4. Establish the deck and pipettes

Use **`flex-deck-conventions`** for the A1–D4 grid, slot constraints (D3 waste-
chute conflict, column-4 staging rules), module loading, and trash/waste fixtures.
Validate every load name against the allow-list.

### 5. Pull only the technique skills the task needs

**Open-order priority (skill budget is limited):** when the request is NGS /
library prep / indexing PCR / reaction-mix or primer addition / any transfer
≤50 µL with a p50 available, open **`flex-liquid-handling`** and
**`flex-tip-management` first**, then module skills (thermocycler, temp module,
move-labware). Do not spend the whole budget on module skills and skip accuracy.

| If the protocol involves… | Load skill |
|---|---|
| NGS / library prep / indexing PCR / reaction mix / master mix / primer or adaptor addition / any ≤50 µL reagent-into-sample / beads, EtOH, supernatant, wet-lab accuracy | `flex-liquid-handling` |
| Any p50 transfer ≤5 µL (`configure_for_volume`), tip counts, 96-ch vs 8-ch, SINGLE/partial tips, rack swaps | `flex-tip-management` |
| Gripper / `move_labware` / chute disposal / OFF_DECK (not mag-specific) | `flex-move-labware` |
| Magnetic bead binding / washes / cleanup / size selection | `flex-magnetic-block-cleanup` |
| Thermocycling, PCR cycling profiles, enzymatic incubations with lid control | `flex-thermocycler` |
| Keeping reagents cold, PCR plate on the temp module | `flex-temperature-module` |
| Heater-shaker mixing, on-deck lysis, heated bead drying | `flex-heater-shaker` |
| Separate primer plate vs bulk tube/reservoir vessel layout | `flex-deck-conventions` |

Skip `flex-liquid-handling` only for plain bulk aqueous `transfer` / `distribute`
when default flow rates are fine — **not** for PCR setup or ≤50 µL library-prep
transfers. Prefer `get_liquid_class` + `transfer_with_liquid_class` (RAG) when the
request asks for liquid-class / viscosity / volatility handling.

### 6. Return source for host verification (mandatory)

Use **`flex-protocol-simulation`** for the gate contract. Sandbox
`opentrons_simulate` is optional self-check only; you cannot call the Protocol
Analysis API. Return the `.py` to the host pipeline (preferred / authoritative
gate), then repair from diagnostics it supplies until analysis is clean.

### 7. Summarize for human approval

Deliver the `.py` plus a plain-language summary of what the protocol physically
does, the deck layout, pause points, and worst-case waste volume.

---

## File structure and step order

A Flex protocol, in its most basic form
(`/workspace/knowledge/python-api/docs/index.md`):

1. Provides metadata (who made it, what it is for).
2. Specifies robot type and `apiLevel` in `requirements`.
3. Loads labware, pipettes, and optional modules.
4. Commands the robot to act.

Required section order inside `run()`:

```text
1. Read parameters (protocol.params.X)
2. Load trash / waste chute
3. Load modules (conditionally — guard with booleans when optional)
4. Load labware
5. Load pipettes
6. define_liquid() for every reagent (App loading guide)
7. Define helpers (mixing, supernatant removal, tip/waste tracking…)
8. Protocol steps — wrapped in step groups (see below)
9. Deactivate all modules
```

Always include a deck-layout ASCII diagram in comments near the top. Comments
should explain **why**, not just what.

Keep `math` and `numpy` imported when you use volume splitting / countdown
timers. Import `types` when you need `types.Point()` XY offsets (common in bead
work).

## Runtime parameters (`add_parameters`)

Expose anything a user might change between runs — sample count, dry-run,
incubation times — as a parameter so it becomes a control in the Opentrons App
instead of a code edit. Use `add_str` with `choices` for discrete sets, `add_bool`
for toggles, `add_int` / `add_float` for numeric choices. Access them in `run()`
as `protocol.params.SAMPLES`, etc. See the
`/workspace/knowledge/python-api/docs/runtime-parameters/` docs for patterns
(sample count, dry run, cherrypicking).

**Hard Opentrons UI limits (Analysis rejects longer strings):**

- `display_name` — max **30** characters
- `description` — max **100** characters

Keep `description` to one short clause. Put full behavioral checklists in
comments or in `run()` logic.

## Liquid definitions (`define_liquid`)

Call `protocol.define_liquid(name, description=..., display_color=...)` (or the
equivalent kwargs your pinned API expects) for **every** reagent, then
`well.load_liquid(liquid, volume=…)` into the wells it occupies. This produces
the color-coded loading guide operators follow at setup. Use distinct,
high-contrast colors; group related reagents by color family.

## Conditional module loading (portability)

When a protocol may run with different module configurations, guard module
loading with boolean runtime parameters, and guard every later reference with
the same boolean:

```python
if heater_shaker:
    h_s = protocol.load_module('heaterShakerModuleV1', 'D1')
    h_s_adapter = h_s.load_adapter('opentrons_96_deep_well_adapter')
    sample_plate = h_s_adapter.load_labware(deepwell_type, 'Sample Plate')
    h_s.close_labware_latch()
else:
    sample_plate = protocol.load_labware(deepwell_type, 'D1', 'Sample Plate')
```

## Dry-run mode (`DRYRUN`)

Every protocol should support a `DRYRUN` bool. When on: skip thermocycler
profiles, skip temperature-module activation, return tips instead of dropping
them, shorten delays/incubations, and reduce mixing repetitions. Use one
settling-time variable, e.g. `settling_time = 2 if not DRYRUN else 0.25`.

Keep the App `description` under 100 chars, e.g.
`description="When on, skip delays/thermocycling and return tips."`

## Step grouping (API 2.29+)

Organize protocol steps into named groups so long protocols stay readable in the
editor and in Opentrons App visualization. Step grouping does **not** change
execution — it only organizes the protocol. Prefer the context manager:

```python
with protocol.group_steps(
    name="Aspirate and Dispense Buffer",
    description="Transfer liquid from reservoir to well plate",
):
    pipette.pick_up_tip()
    pipette.transfer(
        volume=50,
        source=reservoir["A1"].bottom(z=1),
        dest=plate["A1"],
    )
    pipette.drop_tip()
```

Alternative (paired start/end):

```python
step_group = protocol.create_and_start_step_group(
    name="Aspirate and Dispense Buffer",
    description="Transfer liquid from reservoir to well plate",
)
# ... commands ...
step_group.end_group()
```

Full docs: `/workspace/knowledge/python-api/docs/groups.md`

**Convention for this skill:** wrap each logical phase of section 8 (Protocol
steps) in its own `with protocol.group_steps(name=..., description=...):` block
— e.g. "Load reagents", "Bind beads", "Wash", "Elute". Use clear names an
operator will recognize in App visualization.

## The four required safety interlocks

Include all four in every protocol. Full code is in the skeleton below.

1. **Liquid-waste volume tracking.** Accumulate µL sent to waste and pause
   before the reservoir overflows (e.g. 180 mL threshold for a NEST 195 mL
   trough, leaving a 15 mL margin). Call the tracker after every dispense to waste.
2. **Tip-drop count tracking.** When using a *trash bin* (not a waste chute),
   count dropped tips and pause before the bin overflows (~150 tips is a
   conservative Flex limit). Skip if a waste chute is used.
3. **Rail-light blink before pauses.** Flash deck rail lights before any
   `protocol.pause()` that needs physical intervention.
4. **Countdown timers during delays.** For delays over ~1 minute, loop with
   `numpy.arange()` and a per-step `msg=` so the App shows remaining time.

Always end by deactivating every module (see the module skills).

---

## Required skeleton (copy and fill)

Copy this file structure exactly. Confirm every load name and `apiLevel` before
delivery — strings marked as patterns are not authoritative. A ready-to-copy
copy also lives at `assets/flex_protocol_skeleton.py`.

```python
"""
Opentrons Flex protocol skeleton.

Copy this file and fill in the specifics. Everything in ALL_CAPS_ANGLE_BRACKETS or
marked TODO is a placeholder. Confirm every labware / pipette / module string and
the apiLevel against the allow-list / installed opentrons package before running —
the strings below are patterns, not guaranteed-current identifiers.

Docs: `/workspace/knowledge/python-api/docs/index.md`
Step groups: `/workspace/knowledge/python-api/docs/groups.md`

Deck layout (edit to match this protocol):
#        1            2             3               4 (staging)
#   A: [ module ]   plate         tip_rack         (reserve)
#   B: [ module ]   reservoir     tip_rack         (reserve)
#   C: temp_mod     tip_rack      tip_rack         (labware)
#   D: mag_block    tip_rack      [waste/trash]    (reserve)
"""

from opentrons import protocol_api
from opentrons import types
import math
import numpy as np

metadata = {
    "protocolName": "<DESCRIPTIVE NAME>",
    "author": "<AUTHOR>",
    "description": "<WHAT THIS PROTOCOL DOES>",
}

requirements = {
    "robotType": "Flex",
    "apiLevel": "2.29",  # TODO: use the pinned apiLevel from the request; do not invent
}


def add_parameters(parameters: protocol_api.Parameters):
    """Runtime parameters -> controls in the Opentrons App.

    Opentrons hard limits (Analysis will reject longer strings):
      display_name  <= 30 characters
      description   <= 100 characters
    Put long behavioral checklists in run() / comments, not in description.
    """
    parameters.add_str(
        variable_name="SAMPLES",
        display_name="Number of Samples",  # <= 30 chars
        default="24x",
        choices=[
            {"display_name": "8 Samples (1 column)", "value": "8x"},
            {"display_name": "16 Samples (2 columns)", "value": "16x"},
            {"display_name": "24 Samples (3 columns)", "value": "24x"},
        ],
    )
    parameters.add_bool(
        variable_name="DRYRUN",
        display_name="Dry Run",
        description="When on, skip delays/thermocycling and return tips.",
        default=False,
    )


def run(protocol: protocol_api.ProtocolContext):
    # ---- 1. Parameters ----
    NUM_COL = int(protocol.params.SAMPLES.replace("x", "")) // 8
    DRYRUN = protocol.params.DRYRUN
    settling_time = 2 if not DRYRUN else 0.25  # single tunable settling variable

    # ---- 2. Trash / waste ----
    # waste_chute = protocol.load_waste_chute()   # NOTE: occupies D3 -> no labware in D3
    # trash = protocol.load_trash_bin("A3")       # alternative: trash bin

    # ---- 3. Modules (guard optional modules with booleans) ----
    # thermocycler = protocol.load_module("thermocyclerModuleV2")  # spans A1+B1
    # mag_block = protocol.load_module("magneticBlockV1", "D1")
    # temp_mod = protocol.load_module("temperature module gen2", "C1")

    # ---- 4. Labware ----
    # sample_plate = protocol.load_labware(
    #     "opentrons_96_wellplate_200ul_pcr_full_skirt", "A2"
    # )

    # ---- 5. Pipettes ----
    # pipette = protocol.load_instrument(
    #     "flex_1channel_1000", "left", tip_racks=[...]
    # )

    # ---- 6. Liquid loading guide ----
    # beads = protocol.define_liquid(
    #     name="AMPure Beads",
    #     description="Vortex before loading",
    #     display_color="#795548",
    # )
    # reservoir["A1"].load_liquid(beads, volume=10000)

    # ============================================================
    # 7. SAFETY INTERLOCKS (required in every protocol)
    # ============================================================
    waste_vol = 0

    def _waste_track(vol, tips_per_col=8):
        nonlocal waste_vol
        waste_vol += vol * tips_per_col
        if waste_vol >= 180000:  # 180 mL: 15 mL margin under NEST 195 mL
            blink()
            protocol.pause("Please empty liquid waste before resuming.")
            waste_vol = 0

    drop_count = 0

    def _tip_drop_track(tips=8):
        nonlocal drop_count
        drop_count += tips
        if drop_count >= 150:  # conservative Flex trash-bin limit
            drop_count = 0
            blink()
            protocol.pause("Please empty the waste bin of all tips before continuing.")

    def blink():
        for _ in range(3):
            protocol.set_rail_lights(True)
            protocol.delay(minutes=0.01667)  # ~1 s
            protocol.set_rail_lights(False)
            protocol.delay(minutes=0.01667)

    def countdown(minutes, msg_prefix="Incubating"):
        """Delay with a live countdown on the App screen."""
        if minutes <= 0:
            return
        for t in np.arange(minutes, 0, -0.5):
            protocol.delay(
                minutes=min(0.5, float(t)),
                msg=f"{msg_prefix}: {t} minutes left.",
            )

    # ============================================================
    # 8. PROTOCOL STEPS (wrap each phase in group_steps)
    # Docs: /workspace/knowledge/python-api/docs/groups.md
    # ============================================================
    with protocol.group_steps(
        name="Setup complete",
        description="Placeholder — replace with the first real phase",
    ):
        # TODO: implement. Use the technique skills for patterns.
        pass

    # Example additional phases:
    # with protocol.group_steps(name="Transfer reagents", description="..."):
    #     ...
    # with protocol.group_steps(name="Incubate", description="..."):
    #     countdown(settling_time)

    # ============================================================
    # 9. DEACTIVATE MODULES
    # ============================================================
    # thermocycler.deactivate_block(); thermocycler.deactivate_lid()
    # temp_mod.deactivate()
    # h_s.deactivate_heater()
```
