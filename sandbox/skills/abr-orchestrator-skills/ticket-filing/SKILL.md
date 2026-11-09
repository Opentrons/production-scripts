---
name: ticket-filing
description: Decide whether and how to file a Jira Bug for an ABR failure through the approval-gated file_ticket tool: duplicate checks before filing, what the existing Jira agent actually files (the robot's latest protocol run, project RQA, epic RQA-6052), ticket-worthiness, and how to report the result. OPEN for "file a ticket", "was this ticketed", "is there already a bug for this", or after failure-investigation when the user wants a ticket. SKIP for read-only failure explanations. ABR Orchestrator only.
---

# Ticket Filing

`file_ticket(robot, notes)` deploys the existing **Jira agent** on that robot
(for example `robot="abr6"`). Know exactly what that does before you call it.

## What `file_ticket` really does

| Fact | Consequence |
|---|---|
| It pulls that robot's **latest protocol run** logs from the robot itself; no registry run is needed | It files about whatever ran last on the robot, which may not be the failure the user means |
| `notes` are dropped today | Do not promise the user their notes will appear in the ticket |
| The Jira agent decides if the failure is ticket-worthy; a missing tip is user error and is not filed | "No ticket created" can be the correct outcome |
| It searches RQA Bugs under epic RQA-6052 first. The same bug on another robot is a match: it comments that the failure was seen again on this robot, and notes the other robot. No match creates a new Bug | Do not open a second Bug yourself. `file_ticket` is what adds the comment |
| Roles: developer, operator, admin. Needs human approval | Managers cannot file; say who can |
| The 24/7 loop already calls the same agent after every protocol error | Most failures are already ticketed. Check before filing |

## Workflow

### 1. Is it already ticketed?

If the robot has no registry runs (`query_runs(script_id=<robot>)` is empty),
there is no driver log to check: skip to step 2.

1. Newest registry run for the robot → `get_run(run_id)` → `run_dir`, status, times.
2. Look for keys the loop already filed in this driver's stdout:

   ```bash
   grep -noE 'browse/RQA-[0-9]+' "<run_dir>/stdout.log" | tail -10
   ```

3. `find_similar_failures(run_id=<id>)` → earlier registry runs with the same
   driver-stderr signature. For each, grep its `stdout.log` the same way for
   `RQA-` keys (at most three runs; stop when you find one).

If a key exists for this failure, report it with
`https://opentrons.atlassian.net/browse/<KEY>` and do **not** file. A repeat of
the same bug is a comment on that ticket, including when the robot differs.
Call `file_ticket` only when the user wants that repeat recorded; the Jira
agent comments and does not open a second Bug. Do not ask them to choose.

### 2. Should a ticket be filed by you at all?

File (with approval) when one of these is true:

- The protocol errored but the loop's Jira call never ran or failed: `abr9`'s
  10-minute outcome timeout, a driver that crashed inside the Jira step
  (`KeyError: 'JIRA_…'`, robot HTTP errors), or no `RQA-` line after the error.
- The user explicitly asks for a ticket and step 1 found none.

Do not file for:

- Driver-only problems with no robot failure (Playwright timeouts on a tap,
  `LookupError` for a protocol row, CDP connection refused). Those are lab or
  harness issues; tell the user, and offer to describe them for a manual ticket.
- Missing tips or other user error.

### 3. Make sure the robot's latest run is the one

`file_ticket` cannot target an older protocol run. If the robot has started
another protocol since the failure (new `summary file:` lines or Jira lines
after it in `stdout.log`, or the driver is still `running` and looping), warn
the user that the ticket will describe the robot's **current latest** run.
Ask before you continue.

### 4. File

State what will happen ("new Bug in RQA under RQA-6052 for <robot>'s latest
run; the Jira agent may decline if it is user error"), then call
`file_ticket(robot="<robot>", notes="")`. It pauses for approval. Tell the user the
request is waiting for approval.

### 5. Report

After approval and completion, report the returned key and browse URL, or the
Jira agent's reason for not filing. If the result is empty, say the agent
returned nothing and point to the driver's `stdout.log` for its output.

## Anti-patterns

- Calling `file_ticket` before checking `stdout.log` and `find_similar_failures`
  when the robot has registry runs.
- Refusing to file because the registry has no runs for the robot.
- Filing for a run that is not the robot's latest without warning.
- Telling the user notes or a run id will be written into the ticket.
- Inventing a Jira search.
- Filing driver harness errors as robot Bugs.
