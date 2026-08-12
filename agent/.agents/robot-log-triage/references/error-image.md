# Error recovery camera image

When a Flex run enters error recovery, the robot can capture an onboard-camera
still of the **deck at failure time**. The harness downloads it as `error.jpg`
(sandbox CWD / `agent/error.jpg` on the host). Treat it as physical ground truth
alongside the log bundle — not a replacement for logs.

Every capture looks different (labware, gantry pose, lighting, which slots are
occupied). Use the checklist below for **any** image; do not assume tip racks,
collisions, or a specific slot from a prior incident.

## How to open it

Use the environment’s image/read tool on the file (do not skip because logs
already named an error kind):

```text
error.jpg                    # usual download path in the sandbox
# or, if still beside logs:
logs/latest/error.jpg
```

If the file is missing, note that in the diagnosis and continue with logs only —
camera capture is optional per run.

## What the frame typically shows (general)

| Region | What you are looking at |
|---|---|
| Black grid surface | Deck slots (columns labeled along an edge; printed A1–D3/D4 diagram may appear in a corner) |
| Large silver rectangular assembly | Pipette gantry / head — position relative to slots is high signal |
| Colored plastic blocks (often teal) | Tip racks (full/partial/empty tips may be visible) |
| Clear / white vessels | Reservoirs, plates, tubes, waste containers |
| Empty silver plates | Unoccupied deck cutouts / module mounts |
| Blurred frame / pillars / LED strip | Enclosure geometry — ignore for diagnosis unless it occludes the deck |
| Floor / trash / boxes under the table | Lab background through gaps — ignore |

Camera angle is usually high and slightly oblique (front/side of enclosure).
Some slots may be occluded by the gantry or door frame — say so explicitly
rather than inventing labware under the head.

## Checklist (always re-derive from *this* image)

Work top-to-bottom; write 3–6 concrete observations, not a prose tour.
**Inventory first** — describe what you see before folding in the log’s error
kind or the protocol’s expected slots.

1. **Gantry pose**
   - Over which column / approximate slot is the head?
   - Hovering above labware, pressed into it, or clear of the deck?
   - Tilted / skewed vs square to the deck (possible crash or stall)?
2. **Deck inventory (independent)**
   - Which slots look occupied vs empty? What kind of item in each
     (tip rack, reservoir, plate, module, unknown)?
   - Prefer approximate position when labels are unclear (“column 2, near
     back”) over inventing a precise slot ID you cannot justify.
3. **Failed-command locus**
   - Does the head sit over the same region the failed `commandType` /
     params imply?
   - Match or mismatch is itself evidence — do not assume match.
4. **Labware presence & seating**
   - Items lifted, rotated, not fully seated, or unexpected extras?
5. **Tips & consumables**
   - Tips missing from a region, loose tips on deck, partial racks — only
     after the slot/item inventory above.
6. **Obstructions / debris**
   - Dropped tips, shifted lids, unexpected objects in the motion path?
7. **Modules / fixtures (if visible)**
   - Thermocycler lid state, heater-shaker latch, waste chute occupancy —
     only if relevant to the logged error.

Do **not** invent slot IDs you cannot see. Prefer “middle of column 2, near
front” over guessing `C2` when labels are unclear; refine with deck diagram in
the image or with `flex-deck-conventions` when the reconciliation needs a
precise ID. Mark occluded slots **unknown**, not empty-by-assumption.

## Correlate with logs + protocol (required)

Image alone is ambiguous; logs alone miss physical seating; protocol alone
misses what actually happened. Always pair all three when present — see also
[protocol.md](protocol.md) and the **expected vs observed** gate in `SKILL.md`.

Reasoning order:

1. Build the independent deck inventory (above).
2. Compare to protocol **intended** loads and run_log **claimed** locations.
3. Only then ask whether the logged error kind is a setup contradiction’s
   symptom or a surviving hardware/consumable explanation.

| Signal | Ask of the image |
|---|---|
| Protocol / run_log loads | For each relevant slot: occupied as intended, empty, different item, or unknown? |
| Failed command locus | Head / labware consistent with where software says it acted? |
| Any engine/UI error kind | Does the physical map support that kind, or only a downstream symptom of mismatch? |
| Occlusion / bad angle | What can you *not* assert? |

If the image **contradicts** intended or claimed state, that contradiction is
a first-class finding — do not paper over it by narrating only the UI string.

## When the fix is a protocol change

If diagnosis points to deck layout, tip strategy, liquid-handling parameters,
module usage, or other authoring issues — open Flex skills via `skill-context`
(do not invent Protocol API from memory):

1. `opentrons-flex-protocol-authoring` first for any `.py` edit
2. Then only the nested skills that match what the protocol uses
3. `flex-protocol-simulation` last if a draft was changed

Root-cause mode: report the recommended protocol change; do not drive the ODD
unless explicitly asked.

## Anti-patterns

- Skipping the image when `error.jpg` exists because logs “already named” the kind
- Using the image only to illustrate the logged symptom (skipping an independent inventory)
- Treating one sample photo’s labware layout as universal
- Long scenic descriptions; keep observations tied to reconciliation + the failing command
- Claiming a precise slot/well you cannot see under the gantry
- Opening Flex authoring skills only to narrate the photo — open them when the
  **remediation** is a protocol/deck change
