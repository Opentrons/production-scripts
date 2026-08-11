---
name: flex-magnetic-block-cleanup
description: >
  Passive Magnetic Block V1 bead cleanup / size selection / extraction: plate on/off
  magnet with gripper, drop_offset seating, plate-location tracking, cleanup sequence.
  OPEN when a magnetic block is used for bead binding, washes, elution, or size selection
  (AMPure, SPRI, SMRTbell, Zymo MagBinding, etc.).
  SKIP when beads/EtOH are only pipetted with no magnetic block — use flex-liquid-handling
  instead. Do not open for the word "extraction" alone.
---

# Flex Magnetic Block & Bead Cleanup

The Flex magnetic block is fundamentally different from the OT-2's, and getting the
plate-move mechanics wrong (missing `drop_offset`, two labware objects, occupied-slot
swaps) breaks aspiration in ways that look like pipetting bugs. Establish the move
mechanics first, then use `flex-liquid-handling` for the actual bead/EtOH/eluate
pipetting. Module howto:
`/workspace/knowledge/python-api/docs/modules/magnetic-block.md`.

## The passive magnet — no engage/disengage

The Flex uses a **passive** `magneticBlockV1`: it is always magnetic. There is no
`engage()` or `disengage()`. You "engage" by moving the plate onto the block with the
gripper, and "disengage" by moving it off. Use **one** labware object for the sample
plate and move it around — do **not** create separate `sample_plate_thermo` and
`sample_plate_mag` objects (that OT-2 pattern doesn't apply to the Flex gripper).

## Mandatory `drop_offset` on every mag-block move (critical)

Every `move_labware` call that places a plate on the magnetic block **must** include:

```python
protocol.move_labware(sample_plate, mag_block, use_gripper=True,
                      drop_offset={"x": 0, "y": 0, "z": -1})
```

Without it, the gripper leaves the plate ~1 mm too high on the module. The pipetting
system computes Z-heights from where the plate *should* be per the labware
definition, not where the gripper actually placed it — so every programmed Z is
effectively 1 mm high and tips float above the liquid during aspiration. This applies
to **all** plate types (PCR, deep-well) because it corrects how the plate seats on
the module, not the plate geometry. (A heater-shaker adapter move uses
`z: -1.5` similarly — see `flex-heater-shaker`.) This single missing parameter caused
multiple wet-run failures that were misdiagnosed as Z-height problems for weeks.

## Plate-location tracking pattern

The converged pattern for shuttling one plate between the thermocycler, magnet, and a
staging slot. Track location in one variable and route every move through helpers so
the thermocycler lid opens first and `drop_offset` is never forgotten:

```python
MAG_STAGING_SLOT = 'A2'
plate_location = 'thermocycler'   # 'thermocycler' | 'staging' | 'magnet'

def move_plate_to_staging():
    nonlocal plate_location
    if plate_location == 'staging':
        return
    if plate_location == 'thermocycler':
        thermocycler.open_lid()
    protocol.move_labware(sample_plate, MAG_STAGING_SLOT, use_gripper=True)
    plate_location = 'staging'

def magnet_engage():
    nonlocal plate_location
    if plate_location == 'magnet':
        return
    if plate_location == 'thermocycler':
        move_plate_to_staging()
    protocol.move_labware(sample_plate, mag_block, use_gripper=True,
                          drop_offset={"x": 0, "y": 0, "z": -1})
    plate_location = 'magnet'

def magnet_disengage():
    nonlocal plate_location
    if plate_location == 'magnet':
        protocol.move_labware(sample_plate, MAG_STAGING_SLOT, use_gripper=True)
        plate_location = 'staging'

def move_plate_to_thermo():
    nonlocal plate_location
    if plate_location == 'thermocycler':
        return
    if plate_location == 'magnet':
        move_plate_to_staging()
    thermocycler.open_lid()
    protocol.move_labware(sample_plate, thermocycler, use_gripper=True)
    plate_location = 'thermocycler'
```

## Gripper plate swaps on modules

The gripper can swap plates on/off a module mid-protocol (reagent plate early, primer
plate later):

```python
protocol.move_labware(reagent_plate, waste_chute, use_gripper=True)   # discard spent
protocol.pause("Place primer plate on the temperature module.")
protocol.move_labware(primer_plate, temp_mod, use_gripper=False)      # user-placed
```

## Three-way swap (`LocationIsOccupiedError`)

You cannot directly swap two labware when both target slots are occupied. Use a free
module/slot as temporary parking. The **magnetic block is ideal** because it has no
load/unload state:

```python
# pcr_plate on TC, output_plate on A2, need them swapped
move_plate(pcr_plate, 'magnet')           # TC -> D1 (park)
move_plate(output_plate, 'thermocycler')  # A2 -> TC (frees A2)
move_plate(pcr_plate, 'staging')          # D1 -> A2
```

Don't leave DNA-bearing plates on the magnet longer than necessary — the magnet
starts pelleting beads.

## Bead-cleanup step sequence

A cleanup cycle is: add beads → mix (canonical `bead_mixing`) → bind incubation →
move to magnet → settle → remove supernatant (two-pass) → EtOH wash ×2 → dry →
move off magnet → add elution buffer → mix → incubate → back to magnet → settle →
transfer eluate. All the *pipetting* detail (pre-mix, two-pass removal, EtOH cycle,
elution, flow rates) lives in `flex-liquid-handling` — this skill owns the *plate
moves* around those steps.

**Plate-capacity watch for size selection:** the simulator won't always catch a well
over-fill. Manually trace cumulative volume: size-selection supernatant + second bead
addition can reach 160 µL, which exceeds a 100 µL plate's capacity. Use the 200 µL
full-skirt plate for size selection.

## Verified example

`references/example-protocols.md` holds two known-good bead protocols to ground on:
the NEBNext Ultra II FS library prep (dual 8-channel) and the Zymo Magbead
DNA extraction (8-channel + heater-shaker). Read the one closest to the request.

## Common mistakes

- Missing `drop_offset` on a mag-block move (tips float above liquid).
- Two labware objects for one physical plate.
- Moving to an occupied slot without parking first (`LocationIsOccupiedError`).
- Single-pass supernatant removal or XY offset on the magnet (see `flex-liquid-handling`).
- Leaving a bead plate on the magnet during what should be a resuspension mix (must be
  **off** the magnet to resuspend).
