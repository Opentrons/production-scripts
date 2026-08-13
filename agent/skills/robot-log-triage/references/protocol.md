# Protocol source (this run)

Place the failing run's Protocol API source in the sandbox CWD (host:
`agent/`) before diagnosis. Preferred name:

| File | Role |
|---|---|
| `protocol.py` | Canonical Protocol API source to read |

Other names are fine if that is how the file was provided (e.g. the original
upload name). Optional companions if you have them:

| File | Role |
|---|---|
| `protocol_meta.json` | `protocolId`, metadata, original filename |
| `protocol_deck.json` | Expected loads (labware/modules/pipettes + slots) |

The harness does **not** fetch the protocol yet — supply it manually. Layouts,
instruments, tip strategy, and liquid-handling choices differ every protocol.
Do **not** assume a prior run's slots, tip racks, volumes, or nozzle modes.
Re-derive from the file every time.

## How to open

```bash
ls -lh protocol.py *.py protocol_meta.json protocol_deck.json 2>/dev/null
# Prefer protocol.py; otherwise open the provided protocol .py
head -n 80 protocol.py
```

If no protocol source is present, note that and continue with logs + camera
only.

## Checklist (always re-derive from *this* protocol)

Work against the source; write short factual observations.

1. **Declared deck** — `load_labware` / `load_module` / trash / chute: which
   Flex slots, which load names? Resolve slot maps, lists, and constants to a
   concrete slot ID. Record deck slots separately from well names and from
   nozzle `start` / `configure_nozzle_layout` values — the same token can mean
   a deck slot, a well, or a nozzle start.
2. **Instruments** — pipette model(s), mounts, tip racks attached.
3. **Tip / nozzle strategy** — full rack vs partial, `configure_nozzle_layout`,
   tip tracking / reuse.
4. **Liquid handling near the failure** — volumes, sources/destinations, blowout,
   trash behavior, liquid classes if used.
5. **Moves / modules** — gripper moves, module latch/lid/temp sequences if any.
6. **Internal consistency** — do slot maps, tip-rack lists, and transfer targets
   agree with each other inside the file?

Do not claim a protocol bug from vibe alone. Prefer contradictions with the
camera or the failed command params. Flex skill rules come **after** that
map — they do not replace it.

## Correlate with logs + camera (required)

Feed the protocol’s **intended** state into the expected-vs-observed gate in
`SKILL.md` (alongside run_log **claimed** and camera **observed**).

| Evidence | Ask of the protocol |
|---|---|
| Failed `commandType` + params in `run_log` | Is that command what the source should be doing at that step (slot, well, pipette, tip)? |
| `error.jpg` deck still | Does visible labware match declared loads/slots? Gantry over the labware the source targets? |
| Engine / UI error kind | Is the kind consistent with the operation — or only a symptom of intended/observed mismatch? |

Agreements strengthen the root cause; contradictions are themselves findings
(wrong file provided, mid-run moves, physical setup drift, etc.). Do **not**
treat run_log load locations as confirmation that the deck matches the
protocol — only the camera (or explicit unknown/occlusion) can do that.

## When to open Flex skills

**Open them after the expected-vs-observed map in `SKILL.md` is filled** —
to check API/procedural legality, not to narrate the photo, and not to apply
the write yourself when you are the Error agent. Via `skill-context`:

1. `opentrons-flex-protocol-authoring` first
2. Only nested skills the protocol actually uses (`flex-deck-conventions`,
   `flex-tip-management`, `flex-liquid-handling`, module / move skills, …)
3. **TEMPORARILY DISABLED:** do not open `protocol-agent` / call
   `protocol_agent` — if the protocol must change, describe the edit in
   Recommended fix only. Do not edit the `.py` as Error agent.
   # Re-enable later: If diagnosis says the protocol must change → open
   # `protocol-agent` and call the **Protocol agent** tool (that agent uses
   # Flex skills to write/patch). Do not edit the `.py` as Error agent.
4. `flex-protocol-simulation` only when producing an edited draft (Protocol
   agent — currently disabled)

Use skill rules as the yardstick; do not invent API constraints from memory.

## Anti-patterns

- Skipping the provided protocol source when it exists
- Assuming one sample protocol's deck or tip pattern applies to the next failure
- Declaring “protocol matches the deck” without an intended/claimed/observed
  per-load table
- Treating a `load_labware` location argument as a well or nozzle `start`
- Opening Flex authoring before the deck map has a verdict on each load
- Long rewrites of the whole file when only the failing step matters
- Opening every Flex skill "just in case"
- Inventing that the harness downloaded the protocol when it was placed manually
