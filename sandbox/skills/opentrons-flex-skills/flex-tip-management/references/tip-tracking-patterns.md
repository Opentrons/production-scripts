# Tip Tracking & Reuse Patterns — Full Code

Read this when a protocol switches nozzle modes, has variable sample counts, needs
more tips than fit on-deck between pauses, or reuses tips across washes.

Contents:
1. Manual tip tracking (ALL + SINGLE modes)
2. Conditional tip-rack loading by sample count
3. TipTracker with gripper auto-swap from staging
4. Reserved supernatant tips (`tips_sn`)
5. EtOH-wash tip reuse

---

## 1. Manual tip tracking

For protocols that switch between ALL and SINGLE modes, track column indices
yourself. Note the different well index: A-row (`col*8`) for ALL/8-tip, H-row
(`col*8+7`) for SINGLE-H1.

```python
p50_all_col = 0     # next column in ALL mode
p50_single_col = 0  # next column in SINGLE mode

def get_p50_tip(mode='ALL'):
    nonlocal p50_all_col, p50_single_col
    if mode == 'SINGLE':
        rack = p50_single_rack
        tip = rack.wells()[p50_single_col * 8 + 7]   # H-row for SINGLE H1
        p50_single_col += 1
    else:
        rack = p50_all_racks[p50_all_col // 12]
        tip = rack.wells()[(p50_all_col % 12) * 8]    # A-row for 8-tip ALL
        p50_all_col += 1
    return tip
```

---

## 2. Conditional tip-rack loading by sample count

Racks are consumed **between pauses**, so size the load to the most tip-intensive
phase, not the whole run. Skip racks that won't be used; build pause messages
dynamically so operators are never told to load a nonexistent rack.

```python
# Max columns per tip type in the heaviest phase (Phase 4 here)
max_p50_phase_cols = 5 * NUM_COL
max_p1k_phase_cols = NUM_COL + NUM_COL + 2 + 2 * NUM_COL
# Some phases (e.g. 2b) can exceed Phase 4 for p1000 — take the max
max_p1k_phase_cols = max(
    max_p1k_phase_cols,
    math.ceil(NUM_COL / 4) + NUM_COL + NUM_COL + 2 + 2 * NUM_COL,
)

need_rack2   = max_cols > 12   # 2nd working rack
need_reserve = max_cols > 24   # staging reserve

rack_1  = protocol.load_labware('opentrons_flex_96_tiprack_50ul', 'A3')
rack_2  = protocol.load_labware('opentrons_flex_96_tiprack_50ul', 'C3') if need_rack2 else None
reserve = protocol.load_labware('opentrons_flex_96_tiprack_50ul', 'A4') if need_reserve else None
```

The tracker must handle `None`: build the working list from non-None racks, check
`reserve is not None` before a gripper swap, and only count the reserve in
`cols_remaining()` if it exists and hasn't been swapped.

NEBNext deck-setup scaling this achieves:

| Samples | p50 racks | p1000 racks | Total |
|---|---|---|---|
| 8–16 | 1 | 1 | 2 |
| 24–32 | 2 | 2 | 4 |
| 40 | 3 | 2 | 5 |
| 48–96 | 3 | 3 | 6 |

---

## 3. TipTracker with gripper auto-swap

When a phase needs more columns than fit on-deck (e.g. 36 needed, 24 on-deck), the
gripper discards a spent rack to waste and pulls a reserve rack from a staging slot
into the freed position — up to 36 columns between pauses (24 on-deck + 12 reserve).

```python
class TipTracker:
    """Manages tip racks with automatic gripper swap from staging reserves."""
    def __init__(self, pipette, racks, reserve, staging_slot, protocol, waste):
        self._pip = pipette
        self._racks = list(racks)      # on-deck, pipette-accessible
        self._reserve = reserve        # reserve rack in staging (gripper-only)
        self._staging = staging_slot
        self._protocol = protocol
        self._waste = waste
        self._rack_idx = 0
        self._col_idx = 0

    def get_tip(self):
        if self._col_idx >= 12:
            self._col_idx = 0
            self._rack_idx += 1
            if self._rack_idx >= len(self._racks):
                if self._reserve is None:
                    raise RuntimeError("Out of tips and no reserve rack")
                spent = self._racks[-1]
                self._protocol.move_labware(spent, self._waste, use_gripper=True)
                self._protocol.move_labware(self._reserve, spent.parent, use_gripper=True)
                self._racks.append(self._reserve)
                self._reserve = None
        rack = self._racks[self._rack_idx]
        tip = rack.wells()[self._col_idx * 8]   # A-row well for 8-ch ALL mode
        self._col_idx += 1
        return tip

    def reset(self):
        """Call after each pause where the user reloads all racks."""
        self._rack_idx = 0
        self._col_idx = 0
        self._racks = self._racks[:2]   # keep only working-slot racks
```

Before a gripper swap, confirm a reserve rack is actually physically present in the
staging slot and that the pause message told the operator to load it.

---

## 4. Reserved supernatant tips (`tips_sn`)

The primary extraction reuse pattern. Reserve the first N columns of the first rack
for supernatant removal and reuse each column's tips across every wash.

```python
num_cols = math.ceil(num_samples / 8)
tips1000 = protocol.load_labware('opentrons_flex_96_tiprack_1000ul', 'A1')
tips1001 = protocol.load_labware('opentrons_flex_96_tiprack_1000ul', 'A2')

tips_sn = tips1000.wells()[:8 * num_cols]                       # reserved for supernatant
tips = [*tips1000.wells()[8 * num_cols:96], *tips1001.wells()]  # general pool
tip1k = 0

def tiptrack(pip, tipbox):
    global tip1k
    if tipbox == tips:
        pip.pick_up_tip(tipbox[int(tip1k)])
        tip1k += 8

def remove_supernatant(vol):
    for i, m in enumerate(samples_m):
        m1000.pick_up_tip(tips_sn[8 * i])   # column i's reserved tips
        # ... aspirate supernatant, dispense to waste ...
        m1000.drop_tip(tips_sn[8 * i])      # return to the SAME position for reuse
```

Safe because supernatant tips only touch discarded liquid and the waste reservoir,
and each column's tip set only ever touches that one column — no cross-contamination.
Cuts tip consumption nearly in half for 3–5 wash extractions.

---

## 5. EtOH-wash tip reuse (within one wash cycle)

Reuse the same tips for EtOH addition and removal within a single wash.

```python
wash_tips = {}
for i, col in enumerate(sample_columns):
    p1000.pick_up_tip()
    wash_tips[col] = p1000._last_tip_picked_up_from   # private attr; functional
    # ... EtOH addition ...
    p1000.return_tip()

for col in sample_columns:
    p1000.pick_up_tip(wash_tips[col])
    # ... EtOH removal ...
    p1000.drop_tip()
```

`_last_tip_picked_up_from` is a private attribute — it works but may break in a
future API version, and there is no public equivalent for tip-reuse tracking.
