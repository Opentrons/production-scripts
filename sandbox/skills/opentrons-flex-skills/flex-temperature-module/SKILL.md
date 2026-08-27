---
name: flex-temperature-module
description: >
  Temperature Module Gen2 for chilling/heating reagents (typically 4 C enzymes and
  master mixes). Critical adapter rule when aspirating: use opentrons_96_pcr_adapter,
  not opentrons_96_well_aluminum_block (wrong Z floats tips above liquid).
  OPEN when the protocol uses a temperature module or keeps reagents at 4 C on-deck.
  SKIP when no temperature module is in the protocol.
---

# Flex Temperature Module

Keeps reagents at a set temperature (usually 4 °C for enzymes and master mixes). The
module itself is simple; the one thing that repeatedly breaks protocols is the
adapter choice. Module howto:
`/workspace/knowledge/python-api/docs/modules/temperature-module.md`.

## Basic operations

```python
temp_mod = protocol.load_module('temperature module gen2', 'C1')
temp_adapter = temp_mod.load_adapter('opentrons_96_pcr_adapter')
reagent_plate = temp_adapter.load_labware('opentrons_96_wellplate_200ul_pcr_full_skirt')

temp_mod.set_temperature(4)   # pre-chill

# ... protocol ...

temp_mod.deactivate()         # always deactivate at the end
```

## The adapter rule (critical)

Use **`opentrons_96_pcr_adapter`** (zDimension ≈ 13.85 mm), **not**
`opentrons_96_well_aluminum_block` (≈ 18.16 mm), whenever the protocol **aspirates
from** the plate on the module.

The PCR plate physically nests *into* the aluminum block, but the aluminum-block
definition treats the plate as stacked *on top* of the block — adding ~4.3 mm to
every Z-height. The result: tips float 4.3 mm above the liquid and aspirate air.
This was misdiagnosed as a pipette-volume problem for multiple protocol versions.

The physical aluminum block stays on the module for thermal contact — only the API
adapter definition name changes. The PCR adapter correctly accounts for the nesting.

**The subtle trap:** a protocol that only *dispenses to* a temp-module plate (like the
Zymo Magbead elution plate) can get away with the aluminum-block definition, because a
too-low landing on a dispense is harmless. Do not copy that pattern into a protocol
that aspirates — switch the adapter.

## Reagent-plate aspiration height

Pair the correct adapter with an explicit aspiration height: use `bottom(0.5)` for
reagent-plate aspirations, not the API default `bottom(1.0)`, which floats above the
liquid when a well is nearly empty (e.g. an adaptor reagent at 7.5 µL is only ~0.32 mm
deep on the last column). See `flex-liquid-handling` for the reagent-well pattern.

## Common mistakes

- Using `opentrons_96_well_aluminum_block` when aspirating (tips float 4.3 mm high).
- Relying on the default aspiration height for low-volume reagent wells.
- Leaving the module running at protocol end — always `temp_mod.deactivate()`.
