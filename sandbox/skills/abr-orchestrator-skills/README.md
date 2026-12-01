# ABR Orchestrator Skills

Progressive-disclosure skills for the **ABR Orchestrator** agent
(`abr_orchestrator/agent.py`). The orchestrator answers natural-language
questions about the Flex assay-robot fleet and drives the runner through its
function tools. These skills tell it which tools to call, in what order, how to
read the registry and driver logs, and how to shape the answer for the user's
role.

**Only the ABR Orchestrator opens these.** This folder is the orchestrator's
whole skills source (`abr_orchestrator/sandbox.py`), so the SDK lists exactly
these skills in its prompt and the other agents' skills are not mounted. The
Summary, Jira, Error, Dashboard, and General agents SKIP this folder.

## Two governing rules

1. **The registry is the index, not the whole truth.** A registry run is one
   supervised **driver process** (`python3 main.py <robot>`) that loops forward
   and reverse protocols for up to 7 days. It is not one protocol run.
   Individual protocol runs show up in `protocol_outcomes`, in that driver's
   `stdout.log`, in `sandbox/summaries/`, and in Jira. Live robot state comes
   from `fleet_status`. Never present a registry status as a protocol outcome.
2. **Read-only evidence, gated writes.** Logs, runs, context, and skills are
   mounted read-only. The only writable place is the sandbox root (scratch).
   `start_run`, `cancel_run`, `file_ticket`, `apply_driver_fix`,
   `fix_screen`, and `build_custom_driver` are the only state-changing actions. All but `start_run` need
   human approval. `fix_driver` only proposes a diff.

## Routing

The routing table and the persona table live in the orchestrator's system
prompt (`STATIC` in `abr_orchestrator/agent.py`), so a plain question needs no
skill read. A task skill is opened only for multi-step jobs:

| Skill | When |
|---|---|
| `fleet-status` | "What happened overnight?", "since Monday" on one robot or the fleet |
| `run-control` | Start, stop, or restart a robot driver |
| `failure-investigation` | "Why did X fail?", "is this the same as last week?" |
| `driver-repair` | A pasted driver traceback, "fix the abr2 driver", "resume abr2" |
| `ticket-filing` | "File a ticket", "was this ticketed?", duplicates |
| `run-summary` | "Summary of the runs on 10.1", "summarize these runs": robots, protocols, outcomes, tickets |
| `fleet-report` | Daily/weekly rollups across robots, trends, uptime |
| `manager-brief` / `developer-deep-dive` / `operator-handoff` | Long-form answer shaping by role |

`references/` holds shared facts (`fleet-catalog.md`, `registry-semantics.md`).
It has no `SKILL.md`, so it is not listed as a skill. In the sandbox everything
here is under `.agents/`.

Change a description, the routing table, or a tool, then run
`python -m abr_orchestrator.evals`.
