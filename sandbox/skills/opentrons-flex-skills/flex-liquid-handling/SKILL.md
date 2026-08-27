---
name: flex-liquid-handling
description: >
  Accuracy-sensitive pipetting for library prep and extraction: NGS indexing PCR setup,
  reaction/master mix, primer/adaptor addition, beads, EtOH, supernatant, and any ≤50 µL
  reagent-into-sample work. Covers p50-vs-p1000 selection, flow rates, blow-out/air-gap,
  push_out, conditioning vs master-mix transfer, mix reps, Z-offsets.
  MUST OPEN before module skills for NGS / library prep / indexing PCR / reaction-mix /
  primer addition / ≤50 µL with a p50 — then MUST
  read_skill_resource("flex-liquid-handling", "references/handling-patterns.md")
  before writing (master-mix push_out/air_gap and bead code live there).
  SKIP only plain bulk aqueous transfer/distribute with factory defaults
  (prefer liquid classes via RAG then).
---

# Flex Liquid Handling Best Practices

These patterns are for **accuracy-sensitive** Flex work (beads, organics, viscous
mixes, NGS / indexing PCR setup, reaction-mix and primer addition, other low-volume
library prep). **Do not skip** this skill for PCR-setup or ≤50 µL reagent delivery
just because the liquid is aqueous — volume accuracy still requires p50 selection
and the patterns below. Skip only for plain bulk aqueous `transfer` / `distribute`
when factory defaults are fine, or use Flex liquid classes via
`protocol.get_liquid_class("water"|"glycerol_50"|"ethanol_80")` +
`transfer_with_liquid_class` (confirm with `lookup_api_method` / cheatsheet
paths under `/workspace/knowledge/python-api/docs/liquid-classes/`).

API howtos: `/workspace/knowledge/python-api/docs/building-block-commands/liquids.md`,
`/workspace/knowledge/python-api/docs/complex-commands/`, and
`/workspace/knowledge/python-api/docs/liquid-classes/` — see cheatsheet.

Factory defaults are tuned for speed with aqueous liquids, not library-prep
accuracy — most bugs here are volume shortfalls from too-fast flow rates,
submerged blow-outs, or single-pass supernatant removal.

Priority order: **sample integrity → accuracy → speed.**

The exhaustive detail lives in two references — read the relevant one before
implementing:

- **`references/handling-patterns.md`** — flow-rate tables, bead handling, two-pass
  supernatant removal, EtOH wash, elution, blow-out/air-gap, push_out, slow withdraw,
  conditioning volume, master-mix transfer, mixing, Z-offset table. The canonical
  `bead_mixing()` and `mixing()` functions are here.
- **`references/standardization-rules.md`** — the "define once, reference everywhere"
  rules and the full do-not list. Read this before finalizing any protocol.

## Pipette selection by volume (Rule 1)

- Transfers **≤ 50 µL → p50** with 50 µL tips. The p1000 with 200 µL tips
  under-delivers 25–30% at 25–35 µL (wet-run confirmed).
- Operations **≥ 80 µL → p1000**: reservoir mixing, well mixing after bead addition,
  supernatant removal, EtOH washes.
- Bead transfer needing both a high-volume reservoir mix and an accurate low-volume
  delivery → dual-pipette: p1000 mixes reservoir and holds tip while p50 aspirates
  and delivers.

## Flow-rate management

Set conservative defaults at protocol start, then reduce further for sensitive steps
and **restore afterward**. Factory defaults are far too fast (p1000 + 1000 µL tips
= 716 µL/s!).

```python
p1000.flow_rate.aspirate = 150
p1000.flow_rate.dispense = 150
p1000.flow_rate.blow_out = 150
p50.flow_rate.aspirate = 15
p50.flow_rate.dispense = 15
```

`configure_for_volume()` on the p50 **resets all flow rates** — always re-apply
after calling it. Full per-step rate-multiplier table is in `handling-patterns.md`.

## The rules that most often fix a broken volume

These recur so often they are worth stating up front; the reasoning and code are in
the references.

- **Two-pass supernatant / EtOH removal on the magnet.** Bulk-aspirate at z≈3,
  dispense to waste, then a second 200 µL over-aspiration at z≈0.5 down the center.
  The intermediate dispense empties the tip for full suction on the sweep. Single-pass
  leaves 5–15 µL residual.
- **No XY offset for supernatant on the magnet.** The pellet is on the side *wall*,
  not the floor — aspirate straight down the center. XY offsets are for bead-
  resuspension mixing only.
- **Never aspirate at `bottom(0)`.** The tip seals against the floor and no liquid
  flows. Use `bottom(0.2)` as the absolute minimum.
- **Always `blow_out()` at `well.top(-2)`, never submerged.** `mix()` ends on a
  dispense but ~1–2 µL stays in the tip; a submerged blow-out bubbles the sample and
  the subsequent `drop_tip()` drags sample out on the tip exterior. Blow out above
  the surface so the retained liquid returns to the well.
- **Always pass a `rate` to `mix()`** — defaults (57/160 µL/s) are far too fast and
  whip air into viscous liquid. Use `rate=0.3` for viscous master mixes, `rate=0.5`
  otherwise.
- **Always `protocol.delay(seconds=3)` after `mix()`** before the next action, so
  bubbles rise / tip exterior drains.
- **Split large transfers at 980 µL, not 1000** — 20 µL headroom for the air gap.
  `num_trans = math.ceil(vol / 980)`.
- **Do not use `touch_tip()` in narrow PCR wells** — it shakes the plate. Use
  `move_to(well.top(-2))` + `delay(3)` instead.

## Canonical mixing

Use the 4-position swirl `bead_mixing()` for beads and the two-height `mixing()` for
reagent-into-sample — both in `references/handling-patterns.md`. Both end with a
last-rep deceleration (drop to ~150/100 µL/s and dispense back at the aspiration
point) to settle liquid and reduce bubbles. Mix volume = 70–80% of well volume.
Minimum reps: ≥10 for reagent/bead into sample, 10–20 for elution resuspension,
3–5 (gentle) for PCR reagents.

## Conditioning volume vs master-mix transfer (the >15 µL trap)

- **Small dry-tip transfers (≤15 µL, no pre-mix):** use the conditioning-volume
  pattern — over-aspirate 1–3 µL extra, dispense it back to source, then deliver the
  exact target. Primes the dry tip walls.
- **Transfers > 15 µL after a source-well pre-mix (wet tip):** do **not** use
  conditioning — the wet walls can't grip the heavy column and ~2 µL wicks back on
  withdrawal. Use the "mix-high, reset, pull-low" pattern with `air_gap(2)` and
  `push_out=1.8` (Lig MM 31 µL, Q5 MM 25 µL). Both patterns are in the reference.

## Common mistakes

See the full do-not list in `references/standardization-rules.md`. The highest-impact
ones: single-pass supernatant removal, XY offset on the magnet, submerged blow-out,
missing `rate` on `mix()`, aspirating at `bottom(0)`, and using the conditioning
pattern on a wet-tip >15 µL transfer.
