# Liquid Handling Patterns — Full Detail

Read this for the code and reasoning behind the liquid-handling rules. Contents:

1. Flow-rate reference tables
2. Bead handling (pre-mix, delay, mixing functions, settling, incubation times)
3. Two-pass supernatant removal
4. EtOH wash — complete cycle
5. Elution / resuspension buffer
6. Blow-out and air-gap patterns
7. push_out parameter
8. Slow withdraw
9. Conditioning volume (small dry-tip)
10. Master-mix transfer (>15 µL with pre-mix)
11. Mixing best practices
12. Z-offset reference

---

## 1. Flow-rate reference

Factory defaults (all actions): p1000+1000 µL = 716 µL/s; p1000+200 µL = 160 µL/s;
p1000+50 µL = 57 µL/s; p50+50 µL = 57 µL/s. All far too fast for library prep.

| Operation | Aspirate | Dispense | Notes |
|---|---|---|---|
| Bead aspiration from reservoir | 0.25× | — | avoids pulling air through settled beads |
| Supernatant removal from pellet | 0.25× (25–40 µL/s) | — | don't disturb pellet |
| EtOH addition | 1× | 1× | not touching pellet |
| EtOH removal | 0.5× (50–75 µL/s) | — | pellet well-formed by now |
| Viscous reagent aspiration (MM, beads) | 0.25–0.5× | 0.5× | complete pickup |
| Elution buffer add + mix | 0.5× | 0.5× | gentle |
| Final library transfer | 0.25× | 0.25× | every µL counts |
| Residual EtOH removal | 0.1× (rate=0.15) | — | ultra-slow |

Always restore defaults after a modified operation.

---

## 2. Bead handling (universal)

Applies to AMPure XP, SPRIselect, SMRTbell, Zymo MagBinding, any paramagnetic bead.

**Rule 1 — pre-mix before every aspiration.** Beads settle in minutes. Re-mix every
3–4 columns in multi-column runs.

```python
p1000.mix(10, 150, bead_well.bottom(z=2))          # >= 10 reps
for i, col in enumerate(COLS):
    if i % 4 == 0:
        p1000.mix(5, 100, bead_well.bottom(z=1))
    p1000.aspirate(bead_vol, bead_well.bottom(z=0.5), rate=0.25)
```

Viscous suspensions (HiFi, KAPA) can take an initial high-speed homogenization burst
(60–80 reps at 1000–2000 µL/s) then moderate mixing before each subsequent aspiration.

**Rule 2 — delay after aspirating viscous reagents.** A 3–5 s delay lets liquid
settle in the tip and prevents dripping in transit:

```python
p1000.aspirate(85, bead_well.bottom(z=0.4), rate=0.25)
protocol.delay(seconds=3)
p1000.dispense(85, dest.bottom(z=1))
```

**Rule 3 — post-addition mixing uses multiple XY positions.** The canonical
`bead_mixing()` sweeps 4 XY positions per well:

```python
def bead_mixing(well, pip, mvol, reps=8):
    """Canonical bead mixing — 4-position XY swirl."""
    center = well.top().move(types.Point(x=0, y=0, z=5))
    aspbot = well.bottom().move(types.Point(x=0, y=1.75, z=1))    # south, low
    asptop = well.bottom().move(types.Point(x=0, y=-1.75, z=5))   # north, high
    disbot = well.bottom().move(types.Point(x=0, y=1.75, z=3))    # south, mid
    distop = well.top().move(types.Point(x=0, y=1, z=0))          # center, top
    vol = min(mvol, 1000) * 0.9   # 0.9x prevents overflow at high speed
    pip.flow_rate.aspirate = 500
    pip.flow_rate.dispense = 500
    pip.move_to(center)
    for i in range(reps):
        pip.aspirate(vol, aspbot); pip.dispense(vol, distop)
        pip.aspirate(vol, asptop); pip.dispense(vol, disbot)
        if i == reps - 1:                      # last-rep deceleration
            pip.flow_rate.aspirate = 150
            pip.flow_rate.dispense = 100
            pip.aspirate(vol, aspbot); pip.dispense(vol, aspbot)  # settle
    pip.flow_rate.aspirate = 300
    pip.flow_rate.dispense = 300
```

Two-height general mixing (reagent into sample):

```python
def mixing(well, pip, mvol, reps=8):
    asp = well.bottom(1)
    disp = well.top(-8)               # high dispense = turbulent
    vol = min(mvol * 0.9, 1000)
    pip.flow_rate.aspirate = 500; pip.flow_rate.dispense = 500
    for i in range(reps):
        pip.aspirate(vol, asp); pip.dispense(vol, disp)
        if i == reps - 1:
            pip.flow_rate.aspirate = 150; pip.flow_rate.dispense = 100
            pip.aspirate(vol, asp); pip.dispense(vol, asp)
    pip.flow_rate.aspirate = 300; pip.flow_rate.dispense = 300
```

The ±1.75 mm Y offsets suit standard 96-well geometry. The last-rep slowdown is in
every Opentrons-authored bead protocol.

**Rule 4 — one tunable settling variable:** `settling_time = 2 if not DRYRUN else 0.25`
(minutes). 2 min for AMPure/Zymo; 3.5 min for NucleoMag.

**Rule 5 — incubation times:** bead binding 5–10 min; magnetic separation 3–5 min;
elution 2–5 min; EtOH contact 30 s; drying 1–3 min (don't over-dry — beads crack).
With a heater-shaker, do binding mixing on the H-S at 1800 rpm, then move to the magnet.

---

## 3. Two-pass supernatant removal

```python
# Pass 1: bulk
p1000.move_to(well.center())
p1000.aspirate(vol, well.bottom(z=3), rate=0.25)
p1000.move_to(well.top())
p1000.dispense(vol, waste.top(z=0))
p1000.blow_out(waste.top())
# Pass 2: sweep (200 uL command, ~10 uL liquid + air)
p1000.move_to(well.center())
p1000.aspirate(200, well.bottom(z=0.5), rate=0.1)
p1000.move_to(well.top())
p1000.dispense(200, waste.top(z=0))
p1000.blow_out(waste.top())
```

`move_to(well.center())` before each descent prevents wall scraping. Pass 2 is
straight down the center (no XY offset) — the pellet is on the wall, the floor is
clear. Single-pass leaves 5–15 µL because the partially-full tip can't sweep residual.

**Void air gaps before re-aspirating** in multi-transfer loops:

```python
num_trans = math.ceil(vol / 980)
vol_per_trans = vol / num_trans
for _ in range(num_trans):
    if p1000.current_volume > 0:
        p1000.dispense(p1000.current_volume, well.top())   # void residual air
    p1000.move_to(well.center())
    p1000.transfer(vol_per_trans, well.bottom(0.5), waste, new_tip='never', air_gap=20)
    p1000.blow_out(waste)
    p1000.air_gap(20)
```

---

## 4. EtOH wash — complete cycle

```python
for wash_num in range(2):
    for col in COLS:                          # ADDITION
        p1000.pick_up_tip()
        p1000.aspirate(etoh_vol, ETOH.bottom(z=1))
        p1000.dispense(etoh_vol, well.top(z=-2))   # from above; don't touch pellet
        p1000.blow_out(well.top(z=-1))
        p1000.drop_tip()
    protocol.delay(seconds=30)                # SOAK (universal 30 s)
    for col in COLS:                          # REMOVAL
        p1000.pick_up_tip()
        p1000.aspirate(etoh_vol - 50, well.bottom(z=3), rate=0.5)
        protocol.delay(seconds=3)
        p1000.aspirate(50, well.bottom(z=0.5), rate=0.25)
        p1000.dispense(etoh_vol, waste.top(z=0))
        p1000.blow_out(waste.top(z=-3))
        p1000.drop_tip()

for col in COLS:                              # RESIDUAL (after final wash, p50)
    p50.pick_up_tip()
    p50.flow_rate.aspirate = 8
    p50.aspirate(20, well.bottom(z=0))
    p50.dispense(20, waste)
    p50.drop_tip()
protocol.delay(minutes=1)                     # DRY (1-3 min)
```

Dispense EtOH from the top so it runs down the wall. Do residual removal with the
p50 at 4–8 µL/s. When tips are reused across washes, give each column its own EtOH
reservoir well (deep-well plate). Under-drying inhibits enzymes; over-drying (>5 min
RT) cracks the pellet. Extraction protocols may dry heated at 55 °C on the H-S for
up to 9 min.

---

## 5. Elution / resuspension buffer

Plate must be **off the magnet** during mixing.

```python
protocol.move_labware(plate, staging_slot, use_gripper=True)     # off magnet first
p50.aspirate(rsb_vol, RSB.bottom(z=0.5))
p50.dispense(rsb_vol, well.bottom(z=0.5), push_out=0)
p50.blow_out(well.bottom(z=2))
p50.mix(20, rsb_vol * 0.8, well.bottom(z=1))
protocol.delay(minutes=2)
protocol.move_labware(plate, mag_block, use_gripper=True)        # back to magnet
protocol.delay(minutes=2)
# Eluate transfer — the most precious liquid: slowest rate, lowest Z
p1000.flow_rate.aspirate = 10
p1000.flow_rate.dispense = 100
p1000.transfer(rsb_vol, well.bottom(0.15), output_well.bottom(5), air_gap=20, new_tip='never')
p1000.blow_out(output_well.top(z=-2))
p1000.air_gap(20)
```

`bottom(0.15)` is the lowest aspiration in any step; `bottom(5)` dispense avoids
splashing. Exception (NEBNext V9): RSB dispensed onto the pellet while still on the
magnet, then moved off for mixing — better pellet contact.

---

## 6. Blow-out & air-gap

Blow out after every dispense — into the well top for reagent additions, into waste
for supernatant. Air gaps prevent dripping over long moves (5–10 µL after EtOH/RSB
aspiration). Split volumes at 980 µL to leave 20 µL for the air gap.

---

## 7. push_out

- `push_out=0` during mixing — no extra air into the sample.
- `push_out=1.8` on a final dispense — complete delivery from p50 tips (Zymo 16S; and
  the NEBNext Lig MM / Q5 MM "mix-high, reset, pull-low" dispenses).

---

## 8. Slow withdraw

```python
def slow_withdraw(pipette, well, z=-3, delay_seconds=1):
    if delay_seconds > 0:
        protocol.delay(seconds=delay_seconds)
    pipette.move_to(well.top(z=z))
```

The 1-s delay lets the tip exterior drain. (Nanopore instead sets `default_speed = 5`
during withdrawal.)

---

## 9. Conditioning volume — small dry-tip only (≤15 µL, no pre-mix)

```python
extra = 3
p50.aspirate(vol + extra, source.bottom(z=0.5))
p50.dispense(extra, source.bottom(z=1))     # return conditioning volume
protocol.delay(seconds=1)
p50.dispense(vol, dest.bottom(z=1))          # deliver exact target
```

Primes dry tip walls so the first µL isn't absorbed. **Do not** use above ~15 µL with
a wet (pre-mixed) tip — the push-back creates a liquid bridge and ~2 µL wicks back.

---

## 10. Master-mix transfer — >15 µL with pre-mix

```python
p50.mix(3, mix_vol, source.bottom(1.0), rate=0.3)   # mix above the V-cone
p50.blow_out(source.top())                          # reset plunger, clear retained ~1.5 uL
protocol.delay(seconds=3)
p50.aspirate(vol, source.bottom(0.5), rate=0.5)     # exact volume, no over-aspirate
p50.move_to(source.top(-2))
p50.air_gap(2)                                      # seal the tip for transit
protocol.delay(seconds=3)
p50.dispense(p50.current_volume, dest, rate=0.5, push_out=1.8)
```

Mix at `bottom(1.0)` (not 0.5) to avoid blasting the V-cone and making bubbles. The
in-air blow-out resets gear backlash and clears retained mix liquid. 25–31 µL is
50–62% of p50 range — accurate without conditioning. `push_out=1.8` ejects the last
~1.8 µL surface tension would retain.

---

## 11. Mixing best practices

Mix volume 70–80% of well volume; two Z-heights (aspirate low z=1–1.5, dispense high
z=2.5–5). Minimum reps: reagent/bead into sample ≥10; elution 10–20; PCR reagents 3–5
(gentle). Standard pattern for every mix:

```python
pipette.mix(10, mix_vol, well.bottom(0.5), rate=0.5)  # ALWAYS pass rate
protocol.delay(seconds=3)
pipette.blow_out(well.top(-2))                         # never submerged
pipette.drop_tip()
```

Use `rate=0.3` for viscous master-mix source wells, `rate=0.5` elsewhere.

---

## 12. Z-offset reference

| Z-offset | Use |
|---|---|
| `bottom(0)` | residual EtOH (p50 only), absolute floor — avoid aspirating here |
| `bottom(0.3–0.5)` | final residual, eluate from pellet |
| `bottom(1)` | standard aspiration for most liquids |
| `bottom(1.5–2)` | mixing aspirate, bead-safe height |
| `bottom(3–3.5)` | bulk supernatant (above pellet) |
| `bottom(5–8)` | mixing dispense, high in well |
| `bottom(well_depth-1)` | near-top dispense (EtOH/buffer down the wall) |
| `top(-1 to -3)` | dispense from above (EtOH, air-multidispense) |
| `top(2 to 5)` | blow-out, withdrawal clearance |

Magnetic-block XY: no offset for supernatant (pellet on wall, floor clear). XY
offsets are for resuspension mixing (sweep beads off walls) only.
