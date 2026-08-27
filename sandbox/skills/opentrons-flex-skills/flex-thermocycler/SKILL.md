---
name: flex-thermocycler
description: >
  Thermocycler Module V2: open/close lid, block/lid temperatures, execute_profile,
  multi-step lid-temp management (frag / ligation / USER / PCR), dry-run profile skip.
  OPEN when writing the thermal program or lid/block control.
  SKIP for PCR reagent-setup alone — open flex-liquid-handling and flex-tip-management
  first for indexing-PCR / library-prep transfers; open this only for cycling/holds.
  Confirm a thermocycler is available before targeting it.
---

# Flex Thermocycler

The Thermocycler Module V2 spans A1+B1 when present. If a protocol needs
thermocycling on a Flex without one, route it to a Flex that has a thermocycler
or add manual off-deck pause prompts. Module howto:
`/workspace/knowledge/python-api/docs/modules/thermocycler.md`.

## Core operations

```python
thermocycler = protocol.load_module('thermocyclerModuleV2')   # no slot arg

thermocycler.open_lid()                 # REQUIRED before any gripper move or pipetting
thermocycler.set_block_temperature(4)   # pre-chill
thermocycler.set_lid_temperature(105)   # heated lid for PCR

thermocycler.close_lid()
thermocycler.execute_profile(
    steps=[
        {'temperature': 98, 'hold_time_seconds': 10},
        {'temperature': 65, 'hold_time_seconds': 75},
    ],
    repetitions=protocol.params.PCR_CYCLES,
    block_max_volume=50,
)
thermocycler.open_lid()
```

Always **open the lid before gripper moves or pipetting** into the TC plate —
forgetting this is a frequent collision cause.

## Lid-temperature management across steps (critical)

The lid temperature does **not** carry over between steps — set it explicitly before
each `execute_profile` / `set_block_temperature`. The classic failure: leaving the
lid hot during a ligation denatures the ligase.

```python
# Frag / end-repair — lid 75 C
thermocycler.set_lid_temperature(75)
thermocycler.execute_profile(steps=[...], repetitions=1, block_max_volume=50)

# Ligation — lid OFF (critical at 20 C)
thermocycler.deactivate_lid()
thermocycler.set_block_temperature(20, hold_time_minutes=15)

# USER enzyme — lid >= 47 C
thermocycler.set_lid_temperature(47)
thermocycler.set_block_temperature(37, hold_time_minutes=15)

# PCR — lid 105 C
thermocycler.set_lid_temperature(105)
thermocycler.execute_profile(steps=[...], repetitions=PCR_CYCLES, block_max_volume=50)
```

Always call `deactivate_lid()` before a ligation (or any low-temperature enzymatic)
step that must not be heated from above.

## Dry-run

Skip profiles when `DRYRUN` is set, and **shorten every module wait** (pre-cool,
holds, incubations) — not only the cycling block:

```python
if not protocol.params.DRYRUN:
    thermocycler.close_lid()
    thermocycler.execute_profile(steps=[...], repetitions=1, block_max_volume=50)
    thermocycler.open_lid()
else:
    # Still exercise lid/block APIs briefly so deck validation is real.
    thermocycler.close_lid()
    thermocycler.set_block_temperature(37, hold_time_seconds=5)
    thermocycler.open_lid()
```

Pair with non-blocking temp-module chill (`start_set_temperature`) in dry-run so
setup validation does not wait for a full 4 °C ramp.

## Deactivation

End the protocol by deactivating both block and lid:

```python
thermocycler.deactivate_block()
thermocycler.deactivate_lid()
```

## Plate moves in and out

Moving the sample plate on/off the thermocycler goes through the plate-location
helpers in `flex-magnetic-block-cleanup` — those open the lid first and keep the
single-labware-object discipline.

## Verified example

`references/example-protocols.md` has the Zymo Quick-16S Plus NGS library prep
(96-channel) — PCR setup, thermocycling, and equal-volume pooling with
96-channel mode switching. Ground on it for amplicon/PCR-setup requests.

## Common mistakes

- Not opening the lid before a gripper move or pipetting into the TC plate.
- Assuming lid temperature carries over — set it before every profile.
- Forgetting `deactivate_lid()` before ligation (denatures ligase).
- Leaving the block or lid running at protocol end.
