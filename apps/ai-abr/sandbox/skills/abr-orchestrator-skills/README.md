# ABR orchestrator skills

Progressive-disclosure skills for the **ABR Orchestrator** agent (`abr_orchestrator/agent.py`). The orchestrator answers natural-language questions about the Flex assay-robot fleet and drives the runner through its function tools. These skills tell the orchestrator which tools to call, in what order, how to read the registry and driver logs, and how to shape the answer for the user's role.

**Only the ABR Orchestrator opens this folder.** `abr_orchestrator/sandbox.py` mounts this folder as the orchestrator's entire skill source, so the SDK lists only these skills in its prompt and omits specialist skills. All specialist agents (summary, Jira, error, release-change, dashboard, screen, driver, custom-driver, and general) skip this folder.

## Two governing rules

Follow these two rules when you edit or add orchestrator skills:

1. **The registry is the index, not the whole truth.** A registry run is one supervised **driver process** (`python3 main.py <robot>` or `python3 main.py custom-<driver_id>`) that loops protocols for up to 7 days. It is not one protocol run. Individual protocol runs appear in `protocol_outcomes`, in that driver's `stdout.log`, in `sandbox/summaries/`, and in Jira. Live robot state comes from `fleet_status`. Never present a registry status as a protocol outcome.
2. **Read-only evidence, gated writes.** Logs, runs, context, and skills are mounted read-only. The only writable directory is the sandbox root (`scratch`). The state-changing tools are `start_run`, `cancel_run`, `file_ticket`, `apply_driver_fix`, `fix_screen`, `build_custom_driver`, and `save_robot_note`. Every state-changing tool except `start_run` requires human approval. `fix_driver` only proposes a diff.

## Routing

The routing table and the persona table live in the orchestrator's system prompt (`STATIC` in `abr_orchestrator/agent.py`), so a plain question needs no skill read. The orchestrator opens a task skill only for multi-step jobs:

| Skill | When to open it |
|---|---|
| `fleet-status` | Questions like "What happened overnight?" or "since Monday" on one robot or the fleet |
| `run-control` | Start, stop, or restart a robot driver |
| `failure-investigation` | Questions like "Why did X fail?" or "Is this the same as last week?" |
| `driver-repair` | A pasted driver traceback, "fix the abr2 driver", or "resume abr2" |
| `ticket-filing` | "File a ticket", "was this ticketed?", or duplicate checks |
| `run-summary` | "Summary of the runs on 10.1" or "summarize these runs": robots, protocols, outcomes, and tickets |
| `fleet-report` | Daily or weekly rollups across robots, trends, and uptime |
| `manager-brief`, `developer-deep-dive`, and `operator-handoff` | Long-form answer shaping by role |

`references/` holds shared facts (`fleet-catalog.md` and `registry-semantics.md`). It has no `SKILL.md`, so the SDK does not list it as a skill. Inside the sandbox, this entire folder lives under `.agents/`.

After you change a skill description, the routing table, or a tool, run `python -m abr_orchestrator.evals`.
