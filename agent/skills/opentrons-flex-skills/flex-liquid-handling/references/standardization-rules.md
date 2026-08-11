# Pattern Standardization Rules & Do-Not List

Read this before finalizing any protocol. Two parts: (A) the "define once, reference
everywhere" discipline, and (B) the consolidated do-not list distilled from every
audited protocol.

---

## A. Standardization discipline

When the same operation appears in multiple places (supernatant removal at four
steps, bead transfer at three), **define the pattern once and reference it
everywhere.** Ad-hoc inline values drift between instances during iterative
development — invisible until a wet run fails.

- **Standardize Z-heights via helper functions.** Define `bead_loc(well, mode)` (or
  equivalent) returning the canonical Z and XY for each operation type; all call
  sites use it. If a wet run demands a height change, edit the *function*, never an
  individual call site. (Fixing one supernatant step z=1.0→0.5 while leaving three
  at 1.0 created a silent inconsistency.)

  | mode | height | offset | use |
  |---|---|---|---|
  | `'sup'` | `bottom(0.5)` | `x=0.5` | near-bottom supernatant (2nd pass) |
  | `'bead'` | `bottom(0.2)` | none | bead pellet contact (residual) |

- **Dynamic source-well mix volumes.** When a reagent well depletes column by column,
  scale the pre-aspiration mix volume to remaining contents: cap at 70% of remaining
  (or p50 max 40 µL, whichever is less), floor at ~17–20 µL. A fixed mix volume that
  exceeds well contents aspirates air and bubbles the master mix.

- **Explicit `bottom(0.5)` for reagent-plate aspirations.** The API default
  `bottom(1.0)` floats above the liquid when a well is nearly empty (Adaptor at
  7.5 µL ≈ 0.32 mm deep). Push-back dispenses can stay at `bottom(1.0)`.

- **Stale comments are bugs.** After changing a Z-height, pipette, or volume, grep
  comments/docstrings for the old value and update them. A comment saying `bottom(0)`
  over code saying `bottom(0.2)` misleads the next reader.

---

## B. Do-not list

**Volume / accuracy**

1. Never use the p1000 for transfers below 50 µL when a p50 is available (25–30%
   under-delivery at 25–35 µL). p50 ≤ 50 µL; p1000 ≥ 80 µL.
2. Never aspirate at `bottom(0)` — the tip seals against the floor. Minimum
   `bottom(0.2)`.
3. Never skip `configure_for_volume()` for sub-5 µL p50 transfers.
4. Never mix viscous reagents at the default API flow rate — pass `rate=0.3`
   (viscous) or `rate=0.5` (else). Fast mixing whips in air.
5. Never aspirate immediately after mixing without a 3-s delay (bubbles / tip drain).
6. Never rely on the default aspiration height for reagent wells — specify
   `bottom(0.5)`.

**Blow-out / withdrawal / transfer**

7. Never `blow_out()` while submerged — always `well.top(-2)`. Submerged blow-out
   bubbles the sample and carries ~1–2 µL out on the tip during `drop_tip()`.
8. Never `drop_tip()` after `mix()` without an intervening `blow_out(well.top(-2))` —
   surface tension holds ~1–2 µL of *sample* that would go to waste.
9. Never withdraw after a pre-mix + aspiration >15 µL without `air_gap(2)` — the wet
   walls can't grip the heavy column and ~2 µL wicks back.
10. Never use the conditioning (over-aspirate/push-back) pattern for >15 µL wet-tip
    transfers — use "mix-high, reset, pull-low" (handling-patterns §10). Conditioning
    is safe for dry-tip transfers at any p50 volume (e.g. RSB 17–33 µL, no pre-mix).
11. Never aspirate more than 980 µL when an air gap will follow — split with
    `math.ceil(vol / 980)`, leaving 20 µL headroom.
12. Never forget to void residual air gaps before re-aspirating in multi-transfer
    loops (`if pip.current_volume > 0: pip.dispense(pip.current_volume, source.top())`).
13. Never use `touch_tip()` in narrow PCR wells — it shakes the plate. Use
    `move_to(well.top(-2))` + `delay(3)`.

**Magnetic-block liquid handling**

14. Never use single-pass aspiration for supernatant / EtOH removal on the magnet —
    use the two-pass over-aspiration sweep.
15. Never use XY offsets for supernatant aspiration on the magnet — the pellet is on
    the wall, the floor is clear; aspirate down the center.

(For the magnet *move* rules — `drop_offset`, three-way swap — see
`flex-magnetic-block-cleanup`. For adapter Z-height rules see `flex-temperature-module`.)
