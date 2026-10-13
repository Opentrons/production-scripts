# ABR Orchestrator Skills

Progressive-disclosure skills for the **ABR Orchestrator** agent
(`abr_orchestrator/agent.py`). The orchestrator answers natural-language
questions about the Flex assay-robot fleet and drives the runner through its
function tools. These skills tell it which tools to call, in what order, how to
read the registry and driver logs, and how to shape the answer for the user's
role.

**Only the ABR Orchestrator opens these.** The Summary, Jira, Error, Dashboard,
and General agents SKIP this whole folder. Their workflows live in their own
system prompts and in `robot-log-triage`, `playwright-cli`, and the other
skills.

## Two governing rules

1. **The registry is the index, not the whole truth.** A registry run is one
   supervised **driver process** (`python3 main.py <robot>`) that loops forward
   and reverse protocols for up to 7 days. It is not one protocol run.
   Individual protocol runs show up in that driver's `stdout.log`, in
   `sandbox/summaries/`, and in Jira. Never present a registry status as a
   protocol outcome.
2. **Read-only evidence, gated writes.** Logs, runs, context, and skills are
   mounted read-only. The only writable place is the sandbox root (scratch).
   `start_run`, `cancel_run`, `file_ticket`, `apply_driver_fix`, and
   `fix_screen` are the only state-changing actions. All but `start_run` need
   human approval. `fix_driver` only proposes a diff.

## Routing index

Open `orchestrator-router` first. Then open at most one task skill. Open a
persona skill only for long-form output.

| Priority | Skill | When |
|---|---|---|
| 1 | `orchestrator-router` | **MUST OPEN** first on every orchestrator turn that needs a skill |
| 2 | `fleet-status` | "What's running?", "status of abr6", "what happened overnight?" |
| 2 | `run-control` | Start, stop, or restart a robot driver |
| 2 | `failure-investigation` | "Why did X fail?", "is this the same as last week?" |
| 2 | `driver-repair` | A pasted driver traceback, "fix the abr2 driver", "resume abr2" |
| 2 | `ticket-filing` | "File a ticket", "was this ticketed?", duplicates |
| 2 | `fleet-report` | Daily/weekly rollups across robots, trends, uptime |
| 3 | `manager-brief` / `developer-deep-dive` / `operator-handoff` | Long-form answer shaping by role |

Paths (from skills root `.agents/`):

```text
abr-orchestrator-skills/<skill-name>/SKILL.md
```

## Budget

The orchestrator runs with small turn and tool-call limits
(`orchestrator.yaml` → `max_turns`, `max_tool_calls`). Every `cat` of a skill
spends one. Prefer: router → one task skill → tools → answer. Use the router's
persona table for short answers instead of opening a persona skill.
