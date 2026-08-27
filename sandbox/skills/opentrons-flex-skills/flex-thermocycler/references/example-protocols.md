# Verified Thermocycler/PCR Example

> Identifiers, `apiLevel`, and volumes are as-observed — confirm current strings
> against the installed `opentrons` package.

## Zymo Quick-16S Plus NGS Library Prep V1–V3 (96-channel)

16S amplicon library prep (Zymo D6440): full-plate PCR setup, thermocycling, and
pooling by equal volume.

- **`flex_96channel_1000` on left.** apiLevel 2.19; 96 samples (full plate);
  waste chute (so D3 is unavailable for labware).
- Modules: Thermocycler V2 (A1+B1), Magnetic Block V1 (D2), Temperature Module Gen2
  (C1, deactivated at start).
- Runtime params: `DryRun` (bool); `using_thermocycler` (bool — if false, pause for an
  external thermocycler).
- Plates (all `opentrons_96_wellplate_200ul_pcr_full_skirt`): premix (B2, sealed),
  DNA sample (B3), reaction/destination (C2), pooled (C3). 50 µL tips in an adapter
  on A3 (full-plate setup), A4 (full-plate DNA aspiration), D1 (column-mode pooling).
- Volumes: premix 9 µL, dna 2 µL, pool 6.5 µL.

**Flow:**
- *PCR setup* — deactivate temp module; TC lid 105 °C; full-plate 50 µL pickup;
  aspirate 2 µL DNA then 9 µL premix **sequentially into the same tips** (one
  full-plate pickup for the whole setup); dispense 11 µL into the reaction plate;
  mix 3× with 7 µL; final dispense `push_out=1.8`; drop tips to chute.
- *Thermocycling* — move reaction plate to TC via gripper; profile 95 °C/10 m initial,
  then 42× (95 °C/30 s → 55 °C/30 s → 72 °C/3 m), 4 °C hold; open lid, deactivate lid.
- *Pooling by equal volume* — switch 96-channel to COLUMN mode (`style=COLUMN,
  start="A1"`, passing `tip_racks` in the configure call); loop all 12 columns:
  aspirate 6.5 µL/column, dispense into column 1 of the pooled plate; blow out after
  each; drop tips.

**Key features:** 96-channel **mode switching** (ALL for setup → COLUMN for pooling);
**sequential aspiration** (DNA then premix into one tip set) to minimize tip use;
very slow flow rates (`rate=0.03`) for low-volume 50 µL-tip work on the 96-channel
head; `push_out=1.8` on the final mix dispense; `using_thermocycler` bypass for
external thermocycling; dry-run returns tips and skips thermal programs.
