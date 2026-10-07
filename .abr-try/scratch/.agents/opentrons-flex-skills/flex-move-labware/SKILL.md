---
name: flex-move-labware
description: >
  Gripper labware moves: protocol.move_labware(use_gripper=...), drop_offset seating on
  modules, latch/lid preconditions, waste-chute disposal, OFF_DECK swaps, move_lid.
  OPEN when the protocol relocates plates/racks onto modules, the chute, or OFF_DECK.
  SKIP for pipetting-only protocols with no labware moves.
---

# Flex Move Labware & Gripper

Official howto: `/workspace/knowledge/python-api/docs/moving-labware.md`
(see `/workspace/knowledge/python-api/cheatsheet.md`). Confirm signatures with
`lookup_api_method("move_labware")` (or `search_api_reference` when sandbox is
off) before coding. Identifiers still come from the allow-list.

## Core API

```python
protocol.move_labware(
    labware,
    new_location,          # slot, module/adapter, WasteChute, TrashBin, OFF_DECK
    use_gripper=False,     # True = Flex gripper; False/omit = manual pause
    pick_up_offset=None,
    drop_offset=None,      # e.g. {"x": 0, "y": 0, "z": -1} on mag block
)
```

- You do **not** load a gripper instrument. Any `use_gripper=True` marks the protocol as needing the gripper.
- OT-2: gripper moves raise; use manual moves only.
- Destination must be the **topmost empty** object (adapter, not the occupied module slot).

## Module preconditions

| Destination | Before move |
|---|---|
| Heater-Shaker | `open_labware_latch()`; often `drop_offset z=-1.5` onto adapter |
| Thermocycler | `open_lid()` |
| Magnetic Block | `drop_offset={"x": 0, "y": 0, "z": -1}` (mandatory seating) |
| Waste chute | `use_gripper=True` only (not for manual moves) |

See `flex-heater-shaker`, `flex-thermocycler`, and `flex-magnetic-block-cleanup` for module-specific sequences.

## Waste chute vs trash bin

```python
chute = protocol.load_waste_chute()   # occupies D3 — no labware in D3
protocol.move_labware(spent_rack, chute, use_gripper=True)
```

Tip drops can target a trash bin or chute; discarding whole labware uses the chute + gripper.

## Off-deck

```python
protocol.move_labware(plate, protocol_api.OFF_DECK)  # always manual
fresh = protocol.load_labware(load_name, protocol_api.OFF_DECK)
protocol.move_labware(fresh, "C1")  # manual on-deck
```

Gripper cannot reach OFF_DECK (`use_gripper=True` raises).

## Lids (API 2.23+)

`protocol.move_lid(source_location=..., new_location=..., use_gripper=True)` moves
supported lids (PCR auto-sealing, tip-rack lids, Tough Universal). Confirm load
names and stack APIs (`load_lid_stack`) via RAG before use.

## Deck clearance

- Column-4 staging slots are gripper-accessible; do not pipette into them as working deck.
- Keep inactive tip racks / plates out of the gripper path between source and destination.
- After moving a plate, keep **one** labware object — do not create a second handle for the same plate on the module.

## Anti-patterns

- Moving onto H-S with latch closed, or onto TC with lid closed.
- Mag-block move without `drop_offset` z=-1 (tips float above liquid).
- `use_gripper=True` to OFF_DECK or on OT-2.
- Targeting a slot that still holds another labware/module.
