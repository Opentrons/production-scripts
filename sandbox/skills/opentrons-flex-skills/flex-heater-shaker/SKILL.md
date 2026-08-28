---
name: flex-heater-shaker
description: >
  Heater-Shaker Module V1: latch open/close around gripper moves, RPM/duration conventions,
  on-deck lysis, bead-binding shakes, heated bead drying, adapter drop_offset.
  OPEN when the protocol shakes or heats a plate on a heater-shaker.
  SKIP when no heater-shaker module is in the protocol.
---

# Flex Heater-Shaker

Used mostly in extraction and high-volume protocols to mix by shaking (gentler and
faster than pipette mixing for bead binding) and to dry beads with heat. It occupies
one slot and needs an adapter matched to the plate. Module howto:
`/workspace/knowledge/python-api/docs/modules/heater-shaker.md`.

## Loading

```python
h_s = protocol.load_module('heaterShakerModuleV1', 'D1')
h_s_adapter = h_s.load_adapter('opentrons_96_deep_well_adapter')      # NEST deep-well
sample_plate = h_s_adapter.load_labware('nest_96_wellplate_2ml_deep')
h_s.close_labware_latch()
```

Match the adapter to the plate: `opentrons_96_deep_well_adapter` for NEST deep-well
plates; `opentrons_universal_flat_adapter` for non-standard / custom deep-well plates
(e.g. Macherey-Nagel 2200 µL). Mismatched adapters cause poor thermal contact,
insecure seating, or gripper failures.

## The latch rule (critical)

The labware latch must be **open before any gripper move** and **closed before any
shake**. Bracket every gripper move:

```python
h_s.open_labware_latch()
protocol.move_labware(plate, h_s_adapter, use_gripper=True,
                      drop_offset={"x": 0, "y": 0, "z": -1.5})
h_s.close_labware_latch()
```

Forgetting to open the latch before a gripper move causes a physical collision.
Forgetting to close it before shaking sends the plate flying off. Use the
`drop_offset` `z=-1.5` on moves onto the H-S adapter (analogous to the `z=-1` on the
magnetic block — see `flex-magnetic-block-cleanup`).

## RPM & duration conventions

| Operation | RPM | Duration | Notes |
|---|---|---|---|
| Cell lysis | 1800–2200 | 1–80 min | protocol- and cell-type dependent |
| Bead binding | 1800–2000 | 5–10 min | keeps beads suspended during binding |
| Wash mixing | 1800–2000 | 5 min | standard for wash steps |
| Elution resuspension | 2000 | 3–5 min | vigorous, fully resuspend pellet |
| Dry shake (pellet loosening) | 2000 | ~20 s | brief shake to loosen dried pellet before adding wash |

The dry-shake-before-wash technique (NucleoMag): a 20-s shake at 2000 rpm with the
plate on the H-S loosens the pellet from the well walls, improving wash contact
without pipette mixing.

**Bead binding on the H-S:** do the binding-incubation mixing on the H-S at ~1800 rpm
for the incubation duration, then move the plate to the magnet for separation.

**Heated bead drying:** extraction protocols can dry heated (e.g. 55 °C for up to
9 min) to drive off residual wash buffer. Set the H-S temperature before the drying
step and deactivate after elution.

## Spreading high-volume reagents across reservoir wells

For high-volume reagents (wash buffers at 500–900 µL × 48 samples ≈ up to 43 mL),
spread the reagent across multiple reservoir wells and index evenly so no single well
runs dry:

```python
wash2 = res.wells()[:6]          # 6 wells for wash 2
for i, well in enumerate(samples_m):
    src = wash2[i // 2]          # every 2 sample columns share a reservoir well
    p1000.aspirate(wash_vol, src)
    p1000.dispense(wash_vol, well.top())
```

The division factor is `num_cols // num_reservoir_wells` rounded up (6 columns across
3 wells → `i // 2`; across 2 wells → `i // 3`).

## Deactivation

Deactivate the heater at the end: `h_s.deactivate_heater()` (and stop the shaker if
still running).

## Common mistakes

- Gripper move without opening the latch first (collision).
- Shaking without closing the latch (plate flies off).
- Wrong adapter for the plate (thermal/seating/gripper failures).
- Missing `drop_offset z=-1.5` on H-S adapter moves.
- A single reservoir well for high-volume reagent at high sample count (runs dry).
