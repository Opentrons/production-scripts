---
name: flex-tip-management
description: >
  Non-trivial tip strategy: tip sizes, 96-ch/8-ch/SINGLE/COLUMN modes, SINGLE-nozzle
  collision rules, tip-rack count by sample columns, gripper rack swaps, tip reuse,
  and p50 configure_for_volume.
  MUST OPEN for any p50 transfer ≤5 µL (indexing primers, adaptor ligation, USER) —
  configure_for_volume then reset before a larger mix; also when sample count drives
  tip-rack math, nozzle layout changes, or tip reuse/swaps.
  SKIP when one fixed tip rack, always-new tips, all volumes >5 µL, and no nozzle
  layout changes — do not open just because the protocol calls pick_up_tip.
---

# Flex Tip Management

Tip handling is where the Flex differs most from the OT-2 and where the subtle,
run-breaking bugs live (SINGLE-mode collisions, out-of-tips mid-phase, low-volume
inaccuracy). Get the strategy right up front. Tip API howto:
`/workspace/knowledge/python-api/docs/building-block-commands/pipette-tips.md`
and `/workspace/knowledge/python-api/docs/pipettes/partial-tip-pickup.md`.

## Tip size selection

The Flex p1000 (1- and 8-channel) accepts 50, 200, and 1000 µL tips. **Use the
smallest tip that covers the volume** — a smaller bore is far more accurate at low
volume.

- Volumes ≤ 200 µL on the p1000 → use **200 µL** tips, not 1000 µL.
- Volumes > 200 µL → 1000 µL tips.
- The **p50 uses 50 µL tips only.** Never fit 200/1000 µL tips on it, and never fit
  a tip larger than the pipette's max volume.

You can load multiple rack types and pick from the right one per step.

## Pipette modes

**96-channel head:** full-plate pickup is the default — one pickup consumes
a whole rack, so minimize pickup/drop cycles. For column work, configure
`style=protocol_api.COLUMN, start="A12"`. Pass `tip_racks` in the
`configure_nozzle_layout` call for column mode.

**8-channel (ALL mode):** the normal column-wise mode; picks a full column of 8 tips.

**Single-well access:** when a single-channel pipette is mounted, prefer it — it
accesses individual wells with no collision math. Only fall back to SINGLE nozzle
mode on an 8-/96-channel pipette when no single-channel is available
(common on 96-channel-only setups).

## The SINGLE-mode nozzle collision (critical)

When an 8-/96-channel pipette runs in SINGLE mode, the **inactive nozzles are still
physically present** and can crash into tips, labware, or fixtures. Rules:

1. **Prefer `start="H1"`** (front-most nozzle), picking tips from the **H row**. The
   inactive nozzles then extend backward (toward row A) off the back of the labware.
   ```python
   p50.configure_nozzle_layout(style=protocol_api.SINGLE, start="H1")
   tip = rack.wells()[col * 8 + 7]   # H-row well
   p50.pick_up_tip(tip)
   ```
2. If you must use `start="A1"` (rear-most nozzle), the SINGLE rack **must sit where
   the slot directly to the south is empty** — inactive nozzles extend forward. Valid:
   D-row slots (D1, D2, D4 — but not D3, the chute) or C2 if D2 is empty. **Never**
   A-row or B-row slots.
3. **Always return to ALL mode** after SINGLE work: `p50.configure_nozzle_layout(style=protocol_api.ALL)`.
4. **Never share a tip rack between SINGLE and ALL modes** — the column tracking will
   conflict and pick from wrong positions.

## configure_for_volume — p50 low-volume accuracy (critical)

The Flex **50 µL** pipettes (1- and 8-channel) have two plunger modes. You **must**
call `configure_for_volume()` before pipetting small volumes, or sub-5 µL transfers
(adaptor ligation, USER enzyme) are wildly inaccurate. This does **not** apply to
the p1000.

```python
p50.configure_for_volume(2.5)     # before a ~2.5 uL transfer (empty tip only)
p50.aspirate(2.5, source)
p50.dispense(2.5, dest)
```

Three caveats that cause real bugs:

- The pipette must **contain no liquid** when you call it, or the API errors.
- It **resets all flow rates** to that mode's defaults — always re-apply custom flow
  rates afterward (see `flex-liquid-handling`).
- After `configure_for_volume(3)` the p50 is in low-volume mode (~30 µL max); a later
  `mix(10, 50)` will raise `InvalidAspirateVolumeError`. Call `configure_for_volume(50)`
  (empty tip) before mixing at the larger volume.

A clean wrapper: `if 1 <= a_vol <= 5 and pipette is p50: configure_for_volume(a_vol)`,
then reset to 50 afterward.

## Managing rack count and running out of tips

Three techniques, in increasing complexity. Full code for the manual tracker, the
conditional-loading calculation, and the gripper auto-swap `TipTracker` class is in
**`references/tip-tracking-patterns.md`** — read it when a protocol needs more tips
than fit on-deck between pauses, or has variable sample counts.

- **Manual tip tracking** — for protocols switching between ALL and SINGLE modes,
  track next-column indices yourself rather than trusting the automatic system.
- **Conditional rack loading** — calculate racks needed from the most tip-intensive
  *phase* (racks are consumed between pauses, not across the whole run) and skip
  loading racks that won't be used. Cuts NEBNext deck setup from 6 racks to as few
  as 2 at low sample counts. Pause messages must be built dynamically so operators
  are never told to load a rack that doesn't exist.
- **TipTracker with gripper auto-swap** — when a phase needs more columns than fit
  on-deck, the gripper discards a spent rack and pulls a reserve rack from a staging
  slot mid-phase. Call `reset()` after each pause where the operator reloads racks.

## Tip reuse strategies

Reuse is essential for extraction / multi-wash protocols. Two established patterns,
detailed in **`references/tip-tracking-patterns.md`**:

- **Reserved supernatant tips (`tips_sn`)** — the primary extraction pattern. Reserve
  the first N columns of the first rack for supernatant removal and reuse each
  column's tips across every wash. Safe because those tips only ever touch discarded
  supernatant + waste for one sample column, so there is no cross-contamination.
- **EtOH wash tip reuse (within one wash cycle)** — reuse the same tips for add +
  remove within a single wash. Uses the private `_last_tip_picked_up_from` attribute
  (works, but may break in future API versions — no public alternative exists).

When to use which:

| Protocol type | Strategy |
|---|---|
| DNA/RNA extraction (3+ washes) | reserved `tips_sn` columns |
| Library-prep bead cleanup (2 EtOH washes) | EtOH-wash reuse, or fresh tips |
| Library prep with size selection | fresh tips throughout (cross-contamination risk) |
| PCR setup / reagent addition | fresh tips always |

When tip reuse is on, use `nest_96_wellplate_2ml_deep` as the reagent reservoir so
each sample column has its own dedicated well — reused tips could otherwise carry
trace contamination between reservoir accesses.

## Common mistakes

- Sharing a rack between SINGLE and ALL modes (column tracking conflicts).
- Placing a SINGLE-`A1` rack in row A/B without an empty slot to the south.
- Skipping `configure_for_volume()` for sub-5 µL p50 transfers.
- Forgetting to re-apply flow rates after `configure_for_volume()`.
- Assuming staging (column-4) slots can be pipetted into — gripper access only.
