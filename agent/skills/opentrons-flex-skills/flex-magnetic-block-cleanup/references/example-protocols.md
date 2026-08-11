# Verified Bead Example Protocols

Two known-good, simulation-passing patterns to ground a new bead protocol on. Match
the request to the closer one and reuse its structure rather than inventing from prose.

> Identifiers, `apiLevel`, and volume defaults below are as-observed in these
> protocols — confirm current strings against the installed `opentrons` package.

---

## Example 1 — NEBNext Ultra II FS DNA Library Prep (dual 8-channel)

Primary reference protocol (NEB E7805, Section 2, inputs ≥ 100 ng).

- **Runs with dual 8-channel pipettes** (p50 left, p1000 right) — all
  operations in ALL (8-tip) mode. *Not* the 96-channel head.
- apiLevel 2.20; 8–96 samples (multiples of 8, runtime parameter); 26 µL gDNA/well.
- Modules: Thermocycler V2, Magnetic Block V1, Temperature Module Gen2.
- Labware: `opentrons_96_wellplate_200ul_pcr_full_skirt`, `nest_12_reservoir_15ml`,
  `nest_1_reservoir_195ml`. Temp-module adapter `opentrons_96_pcr_adapter` (not the
  aluminum block).
- Reagents: 200 µL PCR plate on temp module at 4 °C (ERAT col1, Adaptor col2, USER
  col3, Lig MM cols4–5, Q5 MM cols6–7); 12-well reservoir (beads, EtOH ×4 wells, RSB);
  9 color-coded `define_liquid()` reagents.
- Tips: `TipTracker` with conditional rack loading (2–6 racks by sample count) and
  gripper auto-swap from staging; auto-reload pauses.

**Flow (4 phases, 4 pause points):**
1. Enzymatic — ERAT on 4 °C TC block; frag/end-repair (TC 4 °C 2 m → 37 °C → 65 °C);
   adaptor ligation (20 °C, **lid OFF**); USER enzyme (TC 37 °C, lid 47 °C).
2. *Pause 1* (during USER incubation, zero added time): reload p1000 racks.
3. First bead bind — RSB dilution to 100 µL, 0.4× bead bind (40 µL), transfer 140 µL
   supernatant to transfer plate, discard sample plate. *Pause 1.5*: reload all racks.
4. Second bead bind + washes — mix reservoir before 0.2× beads (20 µL); fresh-tip
   EtOH ×2 with auto-reload; 17 µL RSB elution on magnet then off for mixing.
   *Pause 2*: load PCR plate on TC, primer plate on A2, reload tips.
5. PCR enrichment — 15 µL eluate, 25 µL Q5 MM, 10 µL UDI primers, cycling
   (98/30 s → [98/10 s + 65/75 s]×N → 65/5 m → 4 °C). *Pause 3*: load output plate.
6. Post-PCR cleanup — 0.9× bead bind (45 µL), fresh-tip EtOH ×2, 33 µL RSB elution on
   magnet then off, 30 µL final library transfer to output plate.

**Key correctness features:** `drop_offset` on all mag-block moves; two-pass removal
with 200 µL over-aspiration; supernatant at z=0.5 center (no XY offset); all reagent
aspirations at explicit `bottom(0.5)`; every mix at controlled rate (0.3/0.5) with
3-s delay + `blow_out(top(-2))`; Lig MM (31 µL) and Q5 MM (25 µL) use "mix-high,
reset, pull-low" with `push_out=1.8` (no conditioning at these volumes). All chemistry
values three-way audited (script ↔ manual ↔ NEB).

---

## Example 2 — Zymo Magbead DNA Extraction (8-channel + heater-shaker)

- **Runs with** 8-channel p1000 on right mount. apiLevel 2.22; 48 samples
  (6 columns); trash bin in D3 (not chute).
- Modules: Heater-Shaker V1 (D1), Magnetic Block V1 (C1), Temperature Module Gen2 (A3).

**Deck:**
```
#        1                2                 3               4
#   A: tip_rack_1000     tip_rack_1000     temp_mod        —
#   B: tip_rack_1000     tip_rack_1000     tip_rack_1000   —
#   C: mag_block         reagent_res_2     liquid_waste     —
#   D: heater_shaker     reagent_res_1     [trash_bin]      —
```

- Sample plate (`nest_96_wellplate_2ml_deep` on H-S with `opentrons_96_deep_well_adapter`)
  shuttles between H-S (mixing) and mag block (separation) via gripper, bracketed by
  `open_labware_latch()` / `close_labware_latch()`.
- Elution plate on temp module. **Warning:** this protocol uses
  `opentrons_96_well_aluminum_block` for the elution plate — it works *only* because
  it only *dispenses to* that plate (at `e.bottom(5)`). If you copy this into a
  protocol that *aspirates from* a temp-module plate, switch to
  `opentrons_96_pcr_adapter` or tips float 4.3 mm high.
- Volume defaults: sample 200, bind 600, bead 20, bind2 500, wash1 500, wash2 900,
  wash3 900, elution 50 µL.

**Flow:** bind (H-S 1800 rpm 10 m → magnet 5 m → remove sup) → bind2 (1 m) →
wash1 (2 m) → wash2 (2 m) → wash3 (2 m) → dry beads (55 °C on H-S, 9 min) →
elute (1800 rpm 5 m → magnet 2 m → transfer eluate to elution plate).

**Key features:** `drop_offset z=-1` on mag moves, `z=-1.5` on H-S adapter moves;
global `tip1k` counter across 5 pooled racks, pause every 150 tips; supernatant at
`flow_rate.aspirate=30` from `bottom(3)` then `bottom(1)`; `numpy` countdown delays;
settling 5 m bind / 1 m wash / 2 m elution (shortened in dry run).
