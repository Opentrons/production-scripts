---
name: skill-context
description: >
  First-layer skills router and catalog: which skill to open for a task, and how
  to read only what is needed with find/grep/head instead of loading whole trees.
  MUST OPEN first on every turn that needs skill context — before Flex, ODD,
  Playwright, or any other skill. Nested Flex skills are not in the top-level
  skill index; discover them from this catalog or with the commands below.
  Routes robot failures to robot-log-triage (logs + error.jpg + protocol.py),
  UI recovery to playwright-cli, protocol *writes/patches* to the Protocol
  agent tool via protocol-agent, and Flex technique detail to
  opentrons-flex-skills.
  SKIP never when skills may apply.
---

# Skill Context — First Layer

This is the **entry skill**. Open it before any other skill. Everything else
(Flex protocol skills, log triage, Playwright actions, ODD) comes after you
decide it applies here.

Skills are mounted under `.agents/` in the sandbox (host: `agent/skills/`).
Each skill is a directory with a `SKILL.md` plus optional `references/`,
`assets/`, and `scripts/`.

**Rule:** load the smallest slice of context that unblocks the task. Prefer
frontmatter + targeted `grep` over reading every `SKILL.md` end-to-end.

## Workflow

1. **Start here** — you already opened `skill-context`; do not open peers yet.
2. **Classify the task** (Flex protocol write, robot failure / recovery, ODD
   touchscreen, browser/Playwright, other).
3. **Match a skill** from the catalog below (or discover with the commands).
4. **Confirm with frontmatter** — read only the YAML `description` (`OPEN` / `SKIP` / `MUST OPEN`).
5. **Open that skill** only if the trigger matches. Then read `SKILL.md` body sections you need.
6. **Pull references last** — open `references/*.md` only when the skill body points there.

Do not open sibling skills "just in case." Do not dump entire skill trees into context.

## Catalog overview

### Layer 0 — this skill

| Skill | Use when |
|---|---|
| `skill-context` | **Always first** — routing / discovery / "which skill do I open?" |

### Opentrons Flex (`.agents/opentrons-flex-skills/`)

These live under a nested folder; they may not appear in the session skill index.
Open them by path after this skill says they apply.

Suggested open order — skip anything the request does not need:

| Priority | Skill | Role |
|---|---|---|
| 1 | `opentrons-flex-protocol-authoring` | **MUST OPEN** first for every Flex protocol write **or** failure-time protocol review |
| 2 | `flex-liquid-handling` | NGS / indexing PCR / reaction mix / primers / ≤50 µL accuracy work |
| 2 | `flex-tip-management` | Tip strategy, nozzle modes, ≤5 µL `configure_for_volume`, tip-rack math |
| 3 | `flex-deck-conventions` | Slots, modules, fixtures, named vessels |
| 4 | `flex-thermocycler` | Thermal profiles / lid-block control |
| 4 | `flex-temperature-module` | On-deck chill/heat (e.g. 4 °C reagents) |
| 4 | `flex-magnetic-block-cleanup` | Bead cleanup on magnetic block |
| 4 | `flex-heater-shaker` | Shake / heat on heater-shaker |
| 5 | `flex-move-labware` | Gripper `move_labware` / chute / OFF_DECK |
| 6 | `flex-protocol-simulation` | **Last** — analysis / repair gate after a draft exists |

Paths (from skills root `.agents/`):

```text
opentrons-flex-skills/<skill-name>/SKILL.md
```

Flex skills often point at `/workspace/knowledge/python-api/` for signatures;
prefer those docs + API lookup tools over memorizing identifiers from skill bodies.

### Robot failure / recovery

| Skill | Path | Use when |
|---|---|---|
| `robot-log-triage` | `.agents/robot-log-triage/SKILL.md` | **MUST OPEN** to diagnose any run/on-screen failure from `logs/latest` + `error.jpg` + `protocol.py` — find error kind/code and physical evidence without dumping multi-MB files. Diagnosis only for UI taps; for protocol *writes* (including deck mismatches that a protocol edit or rearrange protocol can fix), open `protocol-agent` and call `protocol_agent` (do not patch `.py` yourself). |
| `protocol-agent` | `.agents/protocol-agent/SKILL.md` | **MUST OPEN** when an automated Protocol API fix can recover the run — including camera-vs-protocol deck mismatches. Error agent: invoke `protocol_agent` with a repair brief — do not rewrite the protocol yourself. Protocol agent: use `opentrons-flex-skills` to write/patch or author a rearrange protocol. Prefer protocol repair over human deck reset. **SKIP** only UI-only fixes, incomplete diagnoses, or failures no protocol change can help. |

### Actions on the robot UI / browser

| Skill | Path | Use when |
|---|---|---|
| `playwright-cli` | `.agents/playwright-cli/SKILL.md` | **MUST OPEN** for any UI action (snapshot, click, type, navigate, confirm recovery). Required after log triage when the fix is on-screen. |
| `opentrons-odd` | `.agents/opentrons-odd/SKILL.md` | ODD screen map / tap conventions — open **after** `playwright-cli` when driving the touchscreen |

## Efficient discovery commands

Run from the skills root (`.agents/`). Prefer `rg` if available; otherwise `grep -R`.

### List all skills (including nested Flex)

```bash
find . -name SKILL.md | sort
```

### Read only frontmatter (trigger text) for every skill

```bash
find . -name SKILL.md -print0 | while IFS= read -r -d '' f; do
  echo "===== $f ====="
  sed -n '1,/^---$/p' "$f" | head -n 40
done
```

Name + description only:

```bash
rg -n --glob '**/SKILL.md' '^(name|description):' -A 8
```

### Find which skill mentions a topic

```bash
rg -n -i --glob '**/SKILL.md' 'thermocycler|magnetic.?block|on-device|playwright|log.?triage|api\\.log|error.?recovery|protocol\\.py'
```

Search references without opening unrelated skills:

```bash
rg -n -i --glob '**/references/**' 'push_out|air_gap|configure_for_volume'
```

### Peek before full-read

```bash
head -n 80 opentrons-flex-skills/flex-liquid-handling/SKILL.md
rg -n '^## ' opentrons-flex-skills/flex-tip-management/SKILL.md
rg -n -C 5 'configure_for_volume' opentrons-flex-skills/flex-tip-management/SKILL.md
```

### Locate supporting files for one skill only

```bash
find opentrons-flex-skills/flex-liquid-handling -type f | sort
ls opentrons-flex-skills/flex-liquid-handling/references/
```

## Decision shortcuts

| Task | After this skill, open | Then maybe |
|---|---|---|
| Write / edit a Flex `.py` protocol (you are Protocol agent, or authoring standalone) | `opentrons-flex-protocol-authoring` | liquid/tip/deck/modules as needed; simulation last |
| Place modules or resolve slot errors | `flex-deck-conventions` | module skill for the hardware involved |
| Diagnose robot run / screen error from logs + `error.jpg` + `protocol.py` | `robot-log-triage` | then `protocol-agent` → `protocol_agent` for automated protocol recovery (including deck mismatches); `playwright-cli` only for UI recovery |
| Automated protocol recovery after a completed diagnosis (Error agent) | `protocol-agent` | call `protocol_agent`; do not patch the `.py` yourself; prefer protocol edit/rearrange over human deck reset |
| Perform any on-device or browser UI action | `playwright-cli` | `opentrons-odd` for ODD screen-map details |
| Browser UI automation / tests | `playwright-cli` | its `references/` only for the feature in use |

## Anti-patterns

- Skipping this skill and opening a domain skill from the index alone.
- Reading every skill under `opentrons-flex-skills/` for a single-module protocol.
- Opening `flex-protocol-simulation` before a draft exists.
- Loading a whole `references/` directory when one file is named in the skill body.
- Using `cat` on large `SKILL.md` files when `head` / `rg -C` would answer the question.
- Dumping whole `api.log` / `serial.log` into context — use `robot-log-triage` instead.
- Skipping `error.jpg` or `protocol.py` during triage when present.
- Acting on the touchscreen after a log diagnosis without opening `playwright-cli`.
- Evaluating a failing protocol without opening `opentrons-flex-protocol-authoring`.
- As Error agent: rewriting `protocol.py` yourself instead of opening `protocol-agent` and calling `protocol_agent`.
- Calling `protocol_agent` before diagnosis is complete, or skipping it for deck/setup mismatches that a protocol edit or rearrange protocol could fix.
