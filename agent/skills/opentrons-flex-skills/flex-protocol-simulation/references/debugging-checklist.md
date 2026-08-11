# Flex Protocol Debugging Checklist

When a protocol fails, check in this order. Most failures are one of the first four.

1. **Syntax check** — `python3 -c "import ast; ast.parse(open('file.py').read())"`.
2. **Simulate** — `opentrons_simulate /path/to/protocol.py`. If it wasn't run before
   delivery, run it now.
3. **Slot conflicts** — anything in D3 with a waste chute? Modules in the right slots?
   (`IncompatibleAddressableAreaError`.)
4. **Tip collisions** — SINGLE-mode racks: is the slot directly to the south clear?
5. **Labware names** — does the string exactly match the Opentrons library / installed
   package? (`LabwareNotFoundError`.)
6. **API version** — is `apiLevel` high enough for the features used?
7. **Module state** — is the thermocycler lid open before gripper moves?
8. **Volume mode** — did you call `configure_for_volume()` for small p50 transfers (and
   re-apply flow rates after)?
9. **Gripper clearance** — is the path between source and destination clear?
10. **Plate-capacity overflow** — the simulator won't always catch this. Manually trace
    cumulative volume per well (e.g. size-selection supernatant + second bead addition
    = 160 µL exceeds a 100 µL plate).
11. **Occupied-slot move** (`LocationIsOccupiedError`) — moving to a slot that already
    holds something? Use the three-way swap (see `flex-magnetic-block-cleanup`).
12. **Reserve-rack availability** — with `TipTracker` gripper auto-swap, is a reserve
    rack actually in the staging slot? Did the pause message tell the operator to load it?
13. **Lab-inventory labware** — are you specifying commonly stocked consumables?
    Cross-check `flex-deck-conventions/references/lab-labware-inventory.md`. Common
    slips: use `opentrons_96_wellplate_200ul_pcr_full_skirt` (not NEST 100 µL),
    `nest_12_reservoir_15ml` (not Opentrons Tough 22 mL), `nest_1_reservoir_195ml`
    (not Opentrons Tough 300 mL).

## Frequent simulator errors and their usual cause

| Error | Usual cause |
|---|---|
| `IncompatibleAddressableAreaError` | slot conflict — often D3 with a waste chute |
| `OutOfTipsError` | tip racks exhausted before the run completes |
| `LabwareNotFoundError` | invalid / misspelled labware load name |
| `PipetteNotAttachedError` | wrong instrument name or mount |
| `LocationIsOccupiedError` | moving labware to an already-occupied slot |
| `InvalidAspirateVolumeError` | mixing at a volume above the current `configure_for_volume()` mode |
