---
name: run-summary
description: Summarize a set of protocol runs for the ABR Orchestrator: every robot, every protocol (forward and reverse), outcomes, protocol errors with their linked Jira tickets, errors with no ticket, and driver stops. OPEN for "summary of all runs on 10.1", "runs on alpha 6", "what ran since Monday", "summarize these runs", or a follow-up asking for a document about runs just listed. SKIP for one robot's latest run (call summarize directly), live status (fleet-status), or uptime/trend reports across periods (fleet-report). ABR Orchestrator only.
---

# Run Summary

A run summary answers: **which robots ran which protocols, how did each run
end, what broke, and was it ticketed.** A count of rows is not a summary. A
reply that names robots only by IP or serial, or that is silent about tickets,
is wrong.

## 1. Scope

Take the scope from the user: a software filter ("10.1", "any alpha", "alpha
6"), a window, robots, or a mix. "10.1 (any alpha)" means
`software="10.1"`, which matches every 10.1 build. A follow-up like "make a
summary about these runs" keeps the previous turn's scope; do not re-scope and
do not call `summarize`, which covers only one robot's latest run.

## 2. Get every outcome

1. `protocol_outcomes(software=…, since=…)` with the user's filters.
2. Every number comes from `counts` (grouped by robot, software, protocol,
   leg, outcome) and `total`. They cover every matching run. `outcomes` holds
   only the newest 20 rows; use it for times and `driver_run_id`s, never for a
   count. When you need the rows of one robot, call
   `protocol_outcomes(robot=<driver id>, …)` for each, all in the same turn.

## 3. Name robots, not addresses

Rows carry `robot` (the driver id, or "unknown robot at <ip>"). Use it. IP and
serial may go in the document's per-robot table, never in place of the name.

## 4. Find errors, tickets, and driver stops

Outcomes do not carry Jira keys, and a driver that dies before a summary screen
records no outcome at all. Do both steps:

1. `query_runs(since=<day before the first outcome>)` and keep rows for the
   in-scope robots. These are the driver processes; note any `failed`,
   `crashed`, `timed_out`, or `cancelled` ones and their `error_excerpt`.
2. One shell command over the `run_dir` of every driver run from step 1 and
   every `driver_run_id` in the outcomes:

```bash
for d in <run_dir_1> <run_dir_2> ...; do
  echo "== $d"
  grep -nE 'browse/RQA-[0-9]+|Jira agent|Traceback|StepError|Error' "$d/stdout.log" | tail -20
  tail -3 "$d/stderr.log" 2>/dev/null
done
```

Pair each `error` outcome with the RQA key logged by the same driver run, in
order. An `error` outcome with no key is **"error, no ticket found"**. Say so,
and offer `file_ticket` after the `ticket-filing` duplicate check. Never file
on your own. A driver stop is not a protocol error and has no ticket unless
stdout shows one.

## 5. Shape

Ticket keys are always links:
`[RQA-<n>](https://opentrons.atlassian.net/browse/RQA-<n>)`. Never print a
bare key. Times are UTC. Run ids are 8 characters.

**Chat reply** (turn that asks "what ran"): at most ~10 lines.

```markdown
**<N> protocol runs on <scope> across <R> robots: <C> completed, <E> errored (<T> ticketed). <D> driver stops.**

- **<robot>** (<version>): <protocol>: <n> runs (<f> forward, <r> reverse), all completed. <driver stop in plain words, if any>.
- **<robot>** (<version>): <protocol>: <n> runs (<f> forward, <r> reverse), <c> completed, <e> errored → [RQA-<n>](https://opentrons.atlassian.net/browse/RQA-<n>) (<what failed, a few words>).
- **Not ticketed:** <errors with no key, or "none">.
```

Name every robot in scope, including one with zero errors. Then offer the
document if the user did not ask for one.

**Document** (the user asks for a summary, report, or write-up): build it once
and call `create_artifact(title, markdown)`. Title:
`<scope> protocol run summary (<first date>–<last date>)`.

```markdown
# <scope> protocol run summary
<window in UTC> · <N> runs · <R> robots · <E> errors · <T> tickets

## Overview
| Robot | Software | Protocol | Forward | Reverse | Completed | Errored | Driver stops |

## Errors and tickets
| When (UTC) | Robot | Protocol (leg) | What failed | Ticket |
<one row per errored run; Ticket is a link or "none found">

## Driver stops
| When (UTC) | Robot | Driver run | Status | Cause (one line from error_excerpt) | Restarted? |
<or "None.">

## Runs by robot
<per robot: one table of runs, with start → end, leg, outcome>

## Coverage
<versions seen per robot; which counts were reconciled; robots in the fleet with no runs in scope; anything unknown and why>
```

Reply in one or two sentences after `create_artifact`: the headline numbers and
the ticket links. Do not repeat the document.

## Anti-patterns

- Naming robots only by IP or serial.
- "None are recorded as failed" without checking stdout for Jira keys and
  `query_runs` for driver stops.
- Counting `outcomes` rows instead of quoting `counts`.
- A document that repeats the chat bullets with nothing added.
- Driver uptime, metrics, or pass-rate judgments; those belong to `fleet-report`, and no healthy ranges exist.
- Speculating about live state ("drivers look stalled"). Recommend `fleet_status` and leave it there.
