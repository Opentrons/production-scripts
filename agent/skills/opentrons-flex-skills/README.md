# Opentrons Flex Protocol Skills

Progressive-disclosure skills for authoring Opentrons Flex Python Protocol API
protocols. An agent loads only the procedural knowledge a given task needs,
stays consistent across sessions, and never carries the whole catalog in context.

## Two governing rules

1. **The layering rule.** Skills hold *stable procedural knowledge* — patterns,
   sequencing, the "why". They do **not** hold volatile facts as authoritative
   content: exact labware/pipette/module load-name strings and the current stable
   `apiLevel` change when Opentrons ships new definitions. Every identifier in these
   skills is a *pattern* to confirm against the installed `opentrons` package or
   the sandbox howto tree (`/workspace/knowledge/python-api/docs/`, map in
   `cheatsheet.md`) before delivery. Prefer `lookup_api_method` / the product
   corpus for signatures.
2. **Skills improve the draft, never certify it.** In this product a protocol is
   only verified after a clean **Protocol Analysis API** pass and human review of
   the science. The sandbox may run `opentrons_simulate` as an optional self-check;
   preferred verification is the host Analysis API, which alone certifies. No skill
   can mark a protocol verified.

## Routing index (stay within the skill-tool budget)

Each `SKILL.md` frontmatter `description` is the **trigger**: it includes
`OPEN` / `SKIP` / `MUST OPEN` cues. The model sees those descriptions in the
system prompt — keep them accurate when editing skills.

Suggested open order (do not open skills the request does not need):

| Priority | Skills | When |
|---|---|---|
| 1. Structure | `opentrons-flex-protocol-authoring` | **MUST OPEN** first for every Flex write |
| 2. Accuracy | `flex-liquid-handling` → `flex-tip-management` | NGS, indexing PCR, reaction mix, primers, ≤50 µL / ≤5 µL |
| 3. Deck | `flex-deck-conventions` | Modules, slot conflicts, distinct named vessels |
| 4. Modules | thermocycler / temperature-module / magnetic-block / heater-shaker | Only modules actually used |
| 5. Moves | `flex-move-labware` | Gripper `move_labware` only |
| 6. Gate | `flex-protocol-simulation` | **Last**, after a draft exists |

**Indexing PCR example (≤8 opens):** authoring → liquid-handling → tip-management
→ deck-conventions → thermocycler → temperature-module → move-labware → simulation.
MUST `read_skill_resource("flex-liquid-handling", "references/handling-patterns.md")`
after opening liquid-handling for NGS / indexing PCR / reaction-mix work.

## When to open the authoring skill

**`opentrons-flex-protocol-authoring`** holds the full file scaffold, runtime
parameters, liquid loading guide, dry-run mode, safety interlocks,
step grouping (`/workspace/knowledge/python-api/docs/groups.md`, API 2.29+), and
technique routing. **MUST OPEN first** for every Flex protocol write — including
trivial single transfers. Skipping authoring is incorrect.

## The catalog

| Skill | Role | Covers |
|---|---|---|
| `opentrons-flex-protocol-authoring` | entry (MUST OPEN) | scaffold/skeleton + step grouping (+ `assets/flex_protocol_skeleton.py`) |
| `flex-deck-conventions` | robot/deck | A1–D4 grid, D3/column-4/D4 rules, module loading, separate primer plate vs bulk tube |
| `flex-move-labware` | technique | gripper, `move_labware`, chute/OFF_DECK, module seating |
| `flex-tip-management` | technique (cross-cutting) | tip sizes, 96-ch/8-ch/SINGLE modes, MUST `configure_for_volume` for ≤5 µL, tip reuse |
| `flex-liquid-handling` | technique (accuracy-sensitive) | library prep / indexing PCR / ≤50 µL p50 rule, beads, EtOH, master mixes |
| `flex-magnetic-block-cleanup` | technique | passive magnet, plate-location tracking, cleanup sequence |
| `flex-thermocycler` | technique | lid/block control, profiles, lid-temp management, dry-run |
| `flex-temperature-module` | technique | chilling reagents; PCR-adapter Z-height rule |
| `flex-heater-shaker` | technique | latch bracketing, RPM conventions, heated drying |
| `flex-protocol-simulation` | validation | host analysis-gate contract + repair from diagnostics |

## Sandbox API docs (API 2.29)

- Cheatsheet (also injected into the system prompt):
  `/workspace/knowledge/python-api/cheatsheet.md`
- Docs root: `/workspace/knowledge/python-api/docs/`
- Step grouping: `/workspace/knowledge/python-api/docs/groups.md`
- Liquid classes: `/workspace/knowledge/python-api/docs/liquid-classes/`
- Moving labware: `/workspace/knowledge/python-api/docs/moving-labware.md`

Public mirror (optional): https://docs.opentrons.com/python-api/

## Notes

Each skill folder follows Anthropic's skill conventions: YAML frontmatter with a
`name` and a triggering-focused `description`, imperative instructions, and
progressive disclosure (a lean SKILL.md with bulk detail in `references/`).
The authoring skill intentionally inlines the full skeleton so one `open_skill`
call (MUST OPEN first on every Flex write) is enough for structural consistency.

When changing any skill description or body, bump `CONFIG.skills_version`.
