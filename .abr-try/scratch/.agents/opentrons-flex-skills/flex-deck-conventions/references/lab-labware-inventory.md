# Recommended Labware Inventory

> **Layering caveat.** This file records commonly stocked consumables
> and which lookalikes to avoid. It is *procedural preference*, not the
> authoritative identifier catalog. The exact load-name strings below can change when
> Opentrons ships new definitions — always confirm the current string against the
> installed `opentrons` package or `https://docs.opentrons.com/v2/` before delivering.

## Plates

| Load name (verify) | Role |
|---|---|
| `opentrons_96_wellplate_200ul_pcr_full_skirt` | **Lab default PCR plate.** Use for all library prep — 200 µL working volume covers size-selection steps that reach 140–160 µL. |
| `nest_96_wellplate_2ml_deep` | Deep-well plate for extraction / high-volume washes (500–900 µL) and on-deck lysis. Also used as a per-column reservoir in tip-reuse workflows. Loads on the heater-shaker with `opentrons_96_deep_well_adapter`. |
| `biorad_96_wellplate_200ul_pcr` | Bio-Rad 200 µL PCR plate. |
| `nest_96_wellplate_100ul_pcr_full_skirt` | **Avoid as default.** Max ~160 µL; too small for bead size-selection (supernatant + second bead addition can reach 160 µL). |

Use the 200 µL full-skirt plate for library prep. Use deep-well any time per-well
volume can exceed 200 µL.

## Reservoirs

| Load name (verify) | Role |
|---|---|
| `nest_12_reservoir_15ml` | **Lab standard** 12-channel reservoir (EtOH, beads, RSB). ~10 mL/well is enough for all protocols at 96 samples. |
| `nest_1_reservoir_195ml` | **Lab standard** single-trough liquid waste (~200 mL). |
| `nest_96_wellplate_2ml_deep` | Deep well used as a reservoir when tip reuse needs one dedicated well per sample column. |

**Do not use** `opentrons_tough_12_reservoir_22ml` or `opentrons_tough_1_reservoir_300ml`
— prefer the NEST equivalents above instead.

## Tube racks

| Load name (verify) | Role |
|---|---|
| `opentrons_24_aluminumblock_nest_1.5ml_snapcap` | 24-well aluminum block for 1.5 mL Eppendorf tubes. |

## Tip racks

| Load name (verify) | Notes |
|---|---|
| `opentrons_flex_96_tiprack_50ul` | p50 uses **only** 50 µL tips. |
| `opentrons_flex_96_tiprack_200ul` | Preferred for p1000 volumes ≤ 200 µL (better low-volume accuracy). |
| `opentrons_flex_96_tiprack_1000ul` | p1000 volumes > 200 µL. |

## Adapters

| Load name (verify) | Use |
|---|---|
| `opentrons_96_pcr_adapter` | PCR plate on the **temperature module** (correct Z height for a nested plate). |
| `opentrons_96_deep_well_adapter` | NEST deep-well plate on the **heater-shaker**. |
| `opentrons_universal_flat_adapter` | Non-standard / custom deep-well plates on the heater-shaker (e.g. Macherey-Nagel 2200 µL). |
| `opentrons_96_well_aluminum_block` | **Avoid when aspirating** — adds ~4.3 mm height, floats tips above liquid. See the temp-module skill. |

Mismatched heater-shaker adapters cause poor thermal contact, insecure seating, or
gripper failures. Match the adapter to the plate.

## Custom labware

Custom definitions are JSON files imported via the Opentrons App
(Labware → Import → select JSON), then loaded with
`protocol.load_labware("<custom_load_name>", slot)`. Always run **Labware Position
Check** after importing to calibrate actual positions. Labs sometimes create custom definitions, e.g.
`biotek_take3_trio_48_microspot_2ul` (BioTek Take3 Trio microvolume plate).

For the custom-labware JSON schema (schema v2) fields, see the Opentrons docs — the
schema is a stable Opentrons format, not a lab-specific convention, so it is not reproduced here.
