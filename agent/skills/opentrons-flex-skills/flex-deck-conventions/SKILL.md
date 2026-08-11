---
name: flex-deck-conventions
description: >
  Flex deck placement and vessel layout: A1–D4 grid, thermocycler A1+B1 span, D3 waste-chute
  conflict, column-4 staging, D4 adapter caveat, module loading, 8-ch vs 96-ch profiles,
  and keeping named vessels separate (primer plate vs bulk reaction-mix tube).
  OPEN when loading modules/fixtures, resolving slot conflicts, choosing pipette profile,
  or the user names distinct reagent vessels.
  SKIP when the deck is already obvious (one plate + tips + trash, no modules, no
  separate named vessels).
---

# Flex Deck Conventions

Getting deck placement wrong is the most common cause of `IncompatibleAddressableAreaError`
and gripper collisions. Establish the deck and pipette setup from these rules before
placing any labware. Deck/slot howto:
`/workspace/knowledge/python-api/docs/deck-slots.md` (cheatsheet).

## The deck grid

The Flex deck is a 4×4 grid, rows A–D, columns 1–4:

```
        Col 1       Col 2       Col 3       Col 4 (staging)
Row A:  A1          A2          A3          A4
Row B:  B1          B2          B3          B4
Row C:  C1          C2          C3          C4
Row D:  D1          D2          D3          D4
```

### Slot constraints — read before placing anything

- **A1 + B1** are consumed by the Thermocycler Module V2 (it spans two slots).
  On a Flex **without** a thermocycler, A1+B1 are free — significantly more
  deck space for labware and tip racks.
- **D3** holds the Waste Chute fixture. When a waste chute is loaded you **cannot**
  place labware in D3 — doing so raises `IncompatibleAddressableAreaError`. This
  has repeatedly broken protocols.
- **Column 4** (A4, B4, C4, D4) are **staging areas**: the gripper can move labware
  to/from them, but pipettes generally cannot aspirate/dispense there. Use them for
  tip-rack reserves and labware staging, never as pipetting targets.
- **D4 staging requires a physical staging-area adapter** installed on the robot
  frame, and not all units have it. Always verify D4 availability; if unconfirmed,
  design to use A4, B4, C4 only.

### Typical library-prep deck layout

```
#        1            2             3               4 (staging)
#   A: [  TC  ]    plate staging  p50_ALL_1       (reserve rack)
#   B: [  TC  ]    reservoir      p50_ALL_2       (reserve rack)
#   C: temp_mod    tip_rack       tip_rack        (primer plate)
#   D: mag_block   tip_rack       [waste chute]   (reserve rack)
```

## Robot profiles — confirm configuration first

The pipette configuration fundamentally changes deck layout, tip management, and
liquid-handling strategy. **Never infer the configuration; ask.**

| Configuration | Pipettes | Modules | Primary use |
|---|---|---|---|
| **96-channel** | 96-channel head (`flex_96channel_1000`) | Thermocycler V2, Mag Block V1, Temp Module Gen2 (typical) | Library prep, high-throughput plate-to-plate |
| **8-/1-channel** | Interchangeable 8-channel + single-channel | Mag Block V1, Temp Module Gen2 (thermocycler optional) | Flexible / tube-to-plate / custom workflows |

**96-channel head:** one pickup consumes an entire 96-tip rack — minimize
pickup/drop cycles. Full-plate pickup is the default (no `configure_nozzle_layout`
needed); use `COLUMN`/`SINGLE` partial modes only when needed. See `flex-tip-management`.

**Interchangeable 8-/1-channel pipettes:** mixing a true single-channel with an 8-channel
eliminates SINGLE-mode nozzle-collision problems entirely — the single-channel
accesses individual wells directly. This is the cleaner choice for protocols needing
both tube-to-plate (single) and column (8-channel) work. If the target Flex has
**no thermocycler**, route thermocycling to a Flex that has one or to manual off-deck
pause prompts.

> A common NEBNext protocol runs with **dual 8-channel pipettes**
> (p50 left, p1000 right), not the 96-channel head. Confirm the pipette setup, not
> just the robot type.

## Module loading

```python
# Thermocycler spans A1+B1 automatically (when present) — no slot argument
thermocycler = protocol.load_module('thermocyclerModuleV2')

# Magnetic block: PASSIVE magnet, always on. No engage()/disengage(); move the
# plate on/off with the gripper. See flex-magnetic-block-cleanup.
mag_block = protocol.load_module('magneticBlockV1', 'D1')

# Temperature module + adapter + plate.
temp_mod = protocol.load_module('temperature module gen2', 'C1')
temp_adapter = temp_mod.load_adapter('opentrons_96_pcr_adapter')
reagent_plate = temp_adapter.load_labware('opentrons_96_wellplate_200ul_pcr_full_skirt')

# Heater-Shaker (occupies one slot, needs an adapter). See flex-heater-shaker.
heater_shaker = protocol.load_module('heaterShakerModuleV1', 'D1')

# Waste chute (occupies D3).
waste_chute = protocol.load_waste_chute()
```

**Critical temp-module adapter caveat:** use `opentrons_96_pcr_adapter`
(zDimension ≈ 13.85 mm), **not** `opentrons_96_well_aluminum_block` (≈ 18.16 mm),
when the protocol *aspirates from* the plate. The aluminum-block definition adds
~4.3 mm of extra height because it treats the plate as stacked on top instead of
nested into the block — tips then float above the liquid. The physical aluminum
block stays on the module for thermal contact; only the API definition changes.
See `flex-temperature-module`.

## Reagent vessels — honor named labware (critical)

If the user names **distinct** vessels, keep them as separate labware objects.
Do **not** silently collapse a primer plate and a bulk reaction-mix tube onto one
PCR plate “for convenience.”

| User says | 8-channel layout | Notes |
|---|---|---|
| Primer / index plate | Its own 96-well PCR plate (often on the temp module) | 1:1 column mapping to the sample plate |
| Bulk reaction mix **tube** | Tube rack + aluminum block for single-channel access, **or** aliquot into a deep-well / reservoir **column** when only 8-channel pipettes are mounted | Document the aliquot step in comments / `pause` if the kit ships a tube |
| Shared cold reagents only | One temp-module plate is fine **when the user did not name separate vessels** | Still separate wells/columns per reagent |

8-channel pipettes cannot aspirate a single Eppendorf tube in one multi-tip
pickup. Prefer: (1) dual 8-/1-channel so the 1-channel hits the tube, or (2)
pre-aliquot the tube into a column the 8-channel can address. Never invent a
merged “reagent plate” that erases a user-specified primer plate.

## Labware inventory

For recommended consumables — and which lookalikes to avoid — read
**`references/lab-labware-inventory.md`**. Remember: that file records common
*stocking preferences*, not the authoritative Opentrons catalog. Always confirm the
exact load-name string against the installed `opentrons` package before delivering.
